"""SentinelGuard uygulama denetleyicisi.

Arayuz (MainWindow) ve sensor / guvenlik modulleri arasindaki baglantiyi
burada kuruyoruz. Gercek Windows kilit ekrani saglamaz.
"""

import logging
import queue
import time
import winsound
from tkinter import messagebox

from sentinelguard.core.alarm_manager import AlarmManager, get_alarm_sound_path
from sentinelguard.core import alarm_sounds, audio_restore, guard, i18n, protection_state, usb_shield
from sentinelguard.core.i18n import t, t_stored
from sentinelguard.core.camera_capture import (
    CameraCapture,
    _read_settings,
    default_settings_path,
    save_setting,
    load_camera_enabled,
    save_camera_enabled,
)
from sentinelguard.core.event_store import EventStore
from sentinelguard.core.motion_settings import (
    load_motion_enabled,
    load_motion_sensitivity,
    save_motion_enabled,
    save_motion_sensitivity,
)
from sentinelguard.core.pin_manager import check_pin_strength
from sentinelguard.core.security_manager import SecurityManager
from sentinelguard.monitors.input_monitor import InputMonitor
from sentinelguard.monitors.lid_monitor import LidMonitor
from sentinelguard.monitors.motion_monitor import MotionMonitor
from sentinelguard.monitors.power_monitor import PowerMonitor
from sentinelguard.monitors.usb_monitor import USBMonitor
from sentinelguard.ui.arm_summary_window import SUMMARY_TIMEOUT_SECONDS, ArmSummaryWindow
from sentinelguard.ui.audio_settings_window import AudioSettingsWindow
from sentinelguard.ui.main_window import MainWindow
from sentinelguard.ui.pin_window import PinWindow
from sentinelguard.ui.pin_change_window import PinChangeWindow
from sentinelguard.ui.main_window import whats_new_items
from sentinelguard.ui.whats_new_window import WhatsNewWindow
from sentinelguard.core.whats_new_state import (
    load_last_seen_version,
    save_last_seen_version,
    should_show_whats_new,
)
from sentinelguard.updates.version_manager import APP_VERSION


logger = logging.getLogger(__name__)


# Olay geçmişi sayfasında gösterilen olay sayısı.
RECENT_EVENT_LIMIT = 10
# Bekci surecin acilmasi icin taninan sure ve yoklama araligi.
GUARD_START_SECONDS = 20.0
GUARD_CHECK_SECONDS = 1.0
# Geri acilan uygulama, eski bekci sirenini birakana kadar en cok bu kadar bekler.
HANDOVER_SECONDS = 5.0
# tick 50 ms'de bir calisir; bu kadar bosluk bilgisayarin uyudugunu gosterir.
SLEEP_GAP_SECONDS = 10.0
_SENSOR_KEYS = {
    "power": "sensor.power", "usb": "sensor.usb",
    "input": "sensor.input", "motion": "sensor.motion",
}
_HEALTH_KEYS = {
    name: f"health.{name}" for name in (
        "active", "preparing", "failed",
        "off_disabled", "off_no_battery", "off_no_adapter",
    )
}
# Ekranda secili dilde; olay gecmisine yazilirken Turkce (STORED_*).
SENSOR_NAMES = i18n.Names(_SENSOR_KEYS)
STORED_SENSOR_NAMES = i18n.Names(_SENSOR_KEYS, stored=True)
WATCHING = {"active", "preparing"}
HEALTH_LABELS = i18n.Names(_HEALTH_KEYS)
STORED_HEALTH_LABELS = i18n.Names(_HEALTH_KEYS, stored=True)


class AlarmDeliveryError(Exception):
    """Olay iletimi/alarm zinciri hatasi; sensor hatasi degildir."""


class SecurityEventRouter:
    """Onaylanan sensor olaylarini guvenlik yoneticisine ve UI'ye iletir."""

    def __init__(self, security_manager, on_event, on_security_event=None):
        self.security_manager = security_manager
        self.on_event = on_event
        self.on_security_event = on_security_event

    def handle_event(self, event_type):
        try:
            accepted = self.security_manager.handle_event(event_type)
            if accepted:
                if self.on_security_event is not None:
                    self.on_security_event(accepted)
                if accepted.kind != "FOLLOWUP":
                    self.on_event()
        except Exception as error:
            raise AlarmDeliveryError(str(error)) from error
        return bool(accepted)


class SentinelGuardApp:
    """Koruma oturumu, sensor dongusu ve pencerelerin yasam dongusu."""

    def __init__(self, root, audio_manager, pin_manager, update_controller=None, clock=time.monotonic):
        self.root = root
        self._preview = None
        self.update_controller = update_controller
        self.audio_manager = audio_manager
        self.pin_manager = pin_manager
        self.audio_window = None
        self.pin_change_window = None
        self.arming_after_id = None
        self.next_power_check = 0.0
        self.monitor_fault = False
        self.sensor_health = {}
        self._last_sensor_health = {}
        self.whats_new_window = None
        self.summary_window = None
        self.summary_deadline = None
        self.closed = False
        self._reset_alarm_session()

        # Gecmis yazilamazsa guvenlik izlemesi durmamalidir.
        try:
            self.event_store = EventStore()
        except Exception as error:
            self.event_store = None
            logger.warning(f"Olay geçmişi başlatılamadı: {error}", exc_info=error)

        # Kamera hatasi korumayi asla durdurmamali.
        self._photo_results = queue.Queue()
        try:
            self.camera_capture = CameraCapture()
        except Exception as error:
            self.camera_capture = None
            logger.warning(f"Kamera modülü başlatılamadı: {error}", exc_info=error)

        self.alarm_manager = AlarmManager(audio_manager)
        self._cleanup_orphan_sounds()
        self.security_manager = SecurityManager(
            self.alarm_manager,
            pin_verifier=self._verify_pin,
            clock=clock,
            on_pin_check=self.check_pin_timeout,
            on_before_disarm=self._release_usb_shield,
        )
        self.pin_window = PinWindow(
            root,
            self.security_manager,
            on_disarmed=self.on_disarmed,
            check_timeout=self.check_pin_timeout,
        )
        self.event_router = SecurityEventRouter(
            self.security_manager,
            self.show_pin_window,
            on_security_event=self._on_security_event,
        )

        self.power_monitor = PowerMonitor(self.event_router)
        self.usb_monitor = USBMonitor(self.event_router)
        self.input_monitor = InputMonitor(self.event_router)
        self.lid_monitor = LidMonitor(self.event_router)
        # Kaldirma alarmi hatasi korumayi asla durdurmamali.
        self._motion_unavailable_logged = False
        try:
            self.motion_monitor = MotionMonitor(self.event_router)
        except Exception as error:
            self.motion_monitor = None
            logger.warning(f"Hareket izleme başlatılamadı: {error}", exc_info=error)

        self.main_window = MainWindow(
            root,
            on_arm=self.prepare_arm,
            on_audio_settings=self.open_audio_settings,
            on_pin_change=self.open_pin_change,
            on_get_sound=self.get_sound,
            on_set_sound=self.set_sound,
            on_preview_sound=self.preview_sound,
            on_get_events=self.get_recent_events,
            on_get_last_alarm=self.get_last_alarm,
            on_request_pin=self.show_pin_window,
            on_list_photos=self.list_photos,
            on_delete_photo=self.delete_photo,
            on_get_arm_summary=self.get_arm_summary,
            on_set_arm_summary=self.set_arm_summary,
            on_get_usb_shield=self.get_usb_shield,
            on_set_usb_shield=self.set_usb_shield,
            on_get_camera_enabled=self.get_camera_enabled,
            on_set_camera_enabled=self.set_camera_enabled,
            on_get_motion_settings=self.get_motion_settings,
            on_set_motion_settings=self.set_motion_settings,
            on_check_update=self.check_updates if update_controller else None,
            on_install_update=self.install_update if update_controller else None,
            on_get_language=self.get_language,
            on_set_language=self.set_language,
        )
        # Eski kodun ve testlerin kullanabildigi isimler.
        self.dashboard = self.main_window
        self.status_var = self.main_window.status_var
        self.arm_button = self.main_window.arm_button

        root.protocol("WM_DELETE_WINDOW", self.close)
        self._release_usb_shield()  # restore_protection silahlanirsa tick yeniler
        root.after(50, self.tick)
        # PIN kurulumu main.py'de zaten bitti; ana pencere kurulduktan sonra goster.
        root.after(600, self._maybe_show_whats_new)

        if update_controller is not None:
            update_controller.bind(
                on_status=self.main_window.set_update_status,
                on_available=self.main_window.set_update_available,
            )
            # Acilista sessizce bir kez bak.
            root.after(3000, self.check_updates)

    # --- Olay gecmisi: UI SQLite dosyasina dogrudan dokunmaz. ---

    def _log_event(
        self, code, category, message, photo_path=None, repeating=False
    ):
        # Gecmis acilamasa bile olay gunlukte kalsin.
        logger.info("%s: %s", code, message)
        store = getattr(self, "event_store", None)
        if store is None:
            return
        try:
            if repeating:
                store.add_repeating(code, category, message)
            else:
                store.add(code, category, message, photo_path=photo_path)
        except Exception as error:
            logger.warning(f"Olay kaydı yazılamadı: {error}", exc_info=error)

    def get_recent_events(self):
        store = getattr(self, "event_store", None)
        if store is None:
            raise RuntimeError(t("error.history_unavailable"))
        return store.recent(limit=RECENT_EVENT_LIMIT)

    def get_last_alarm(self):
        store = self.event_store
        return store.get_last_alarm() if store is not None else None

    def _maybe_show_whats_new(self):
        """Surum degistiyse Yenilikler penceresini bir kez ac; korumada asla."""
        try:
            if self.closed or self.security_manager.is_armed:
                return
            if self.arming_after_id is not None:
                return
            settings_path = self._settings_path()
            if not should_show_whats_new(
                load_last_seen_version(settings_path), APP_VERSION
            ):
                return
            self.whats_new_window = WhatsNewWindow(
                self.root, APP_VERSION, whats_new_items()
            )
            # Yalnizca pencere basariyla olustuysa kaydet.
            save_last_seen_version(APP_VERSION, settings_path)
        except Exception as error:
            logger.warning(f"Yenilikler penceresi açılamadı: {error}", exc_info=error)

    # --- Alarm fotografi ---

    def _settings_path(self):
        return getattr(self.audio_manager, "settings_path", None)

    def _cleanup_orphan_sounds(self):
        try:
            alarm_sounds.cleanup_orphans(self._settings_path() or default_settings_path())
        except Exception as error:
            logger.warning(f"Sahipsiz ses temizliği atlandı: {error}", exc_info=error)

    def get_sound(self, group):
        return alarm_sounds.selected_path(self._settings_path() or default_settings_path(), group)

    def set_sound(self, group, source):
        if self.security_manager.is_armed or self.alarm_manager.alarm_active:
            raise ValueError(t("error.sound_locked"))
        alarm_sounds.set_sound(self._settings_path() or default_settings_path(), group, source)

    def preview_sound(self, group):
        if self.security_manager.is_armed or self.alarm_manager.alarm_active:
            return
        if self._preview and self._preview[0] == group and time.monotonic() < self._preview[1]:
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
            self._preview = None
            return
        path = self.get_sound(group) or get_alarm_sound_path()
        seconds = alarm_sounds.duration(path)
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        self._preview = (group, time.monotonic() + seconds)

    def get_language(self):
        return i18n.read_language_setting(self._settings_path())

    def set_language(self, code):
        # Canli yeniden cizim yok; yeni dil yeniden baslatinca uygulanir.
        i18n.save_language_setting(code, self._settings_path())

    def get_arm_summary(self):
        ui = _read_settings(self._settings_path() or default_settings_path()).get("ui")
        return not isinstance(ui, dict) or ui.get("show_arm_summary") is not False

    def set_arm_summary(self, enabled):
        save_setting("ui", "show_arm_summary", enabled, self._settings_path())

    def get_usb_shield(self):
        ui = _read_settings(self._settings_path() or default_settings_path()).get("ui")
        return not isinstance(ui, dict) or ui.get("usb_shield") is not False

    def set_usb_shield(self, enabled):
        save_setting("ui", "usb_shield", enabled, self._settings_path())
        if not enabled:
            self._release_usb_shield()

    def get_camera_enabled(self):
        return load_camera_enabled(self._settings_path())

    def set_camera_enabled(self, enabled):
        save_camera_enabled(enabled, self._settings_path())

    def get_motion_settings(self):
        path = self._settings_path()
        return load_motion_enabled(path), load_motion_sensitivity(path)

    def set_motion_settings(self, enabled, sensitivity):
        path = self._settings_path()
        save_motion_sensitivity(sensitivity, path)
        save_motion_enabled(enabled, path)

    def _report_motion_unavailable(self):
        # Oturum basina tek kayit.
        if getattr(self, "_motion_unavailable_logged", False):
            return
        self._motion_unavailable_logged = True
        self._log_event(
            "MOTION_UNAVAILABLE", "system",
            t_stored("event.motion_unavailable"),
        )

    def list_photos(self):
        camera = getattr(self, "camera_capture", None)
        if camera is None:
            return []
        return camera.list_photos()

    def delete_photo(self, path):
        camera = getattr(self, "camera_capture", None)
        if camera is None:
            raise RuntimeError(t("error.camera_unavailable"))
        return camera.delete_photo(path)

    def _start_photo_capture(self):
        camera = getattr(self, "camera_capture", None)
        if camera is None:
            return
        try:
            if not self.get_camera_enabled():
                return
            # Thread yalnizca kuyruga yazar; veritabanina ana thread yazar.
            def on_done(path, error):
                self._photo_results.put((path, error))

            # Hareket izleme kamerayi tutuyorsa hazir kareyi kaydet; kare
            # yoksa kamerayi ikinci kez acmaya calisma.
            motion = getattr(self, "motion_monitor", None)
            if motion is not None and motion.running:
                frame = motion.latest_frame()
                if frame is None:
                    on_done(None, t_stored("event.camera_frame_not_ready"))
                else:
                    camera.capture_async(on_done, frame=frame)
            else:
                camera.capture_async(on_done)
        except Exception as error:
            self._log_event("PHOTO_FAILED", "system", t_stored("event.camera_start_failed"))
            logger.warning(f"Kamera hatası: {error}", exc_info=error)

    def _drain_photo_results(self):
        results = getattr(self, "_photo_results", None)
        if results is None:
            return
        while True:
            try:
                path, error = results.get_nowait()
            except queue.Empty:
                return
            if path is not None:
                self._log_event(
                    "PHOTO_CAPTURED", "alarm",
                    t_stored("event.photo_captured"), photo_path=path,
                )
            else:
                self._log_event(
                    "PHOTO_FAILED", "system",
                    t_stored("event.photo_failed", error=error),
                )

    def _verify_pin(self, pin):
        # PIN degerini asla kayda yazma.
        try:
            verified = self.pin_manager.verify_pin(pin)
        except Exception:
            self._log_event("PIN_ERROR", "auth", t_stored("event.pin_error"))
            raise

        # Art arda yanlis denemeler tek satirda sayilir; gecmisi doldurmaz.
        self._log_event(
            "PIN_ACCEPTED" if verified else "PIN_REJECTED",
            "auth",
            t_stored("event.pin_accepted" if verified else "event.pin_rejected"),
            repeating=not verified,
        )
        return verified

    def _lock_pin_record(self):
        lock = getattr(getattr(self, "pin_manager", None), "lock_record", None)
        if lock is not None:
            lock()

    def _unlock_pin_record(self):
        release = getattr(
            getattr(self, "pin_manager", None), "unlock_record", None
        )
        if release is not None:
            try:
                release()
            except Exception as error:
                logger.warning(
                    f"PIN kaydı serbest bırakılamadı: {error}", exc_info=error
                )

    # Olay gecmisine Turkce yazilir (stored=True); gosterirken event_text cevirir.
    EVENT_NAMES = i18n.Names({
        "POWER_DISCONNECTED": "event.power_disconnected",
        "USB_CONNECTED": "event.usb_connected",
        "USB_DISCONNECTED": "event.usb_disconnected",
        "INPUT_DETECTED": "event.input_detected",
        "MOTION_DETECTED": "event.motion_detected",
        "CAMERA_OBSTRUCTED": "event.camera_obstructed",
        "PERSON_DETECTED": "event.person_detected",
        "PIN_TIMEOUT": "event.pin_timeout",
        "MONITOR_ERROR": "event.monitor_error",
        "ALL_SENSORS_FAILED": "event.all_sensors_failed",
        "APP_KILLED": "event.app_killed",
        "LID_CLOSED": "event.lid_closed",
    }, stored=True)

    def _reset_alarm_session(self):
        self._alarm_logged = False
        self._session_sound = None
        self._last_attempt = float("-inf")
        self._active_since = None
        self._recovered = False
        self._issue_codes = set()
        self._followups = {}

    def _alarm_issue(self, code, message):
        if code not in self._issue_codes:
            self._issue_codes.add(code)
            self._log_event(code, "alarm", message)

    def _try_start_siren(self):
        if self._last_attempt == float("-inf"):
            group = alarm_sounds.CAUSE_GROUP.get(self.security_manager.alarm_cause)
            self._session_sound = self.get_sound(group)
        self._last_attempt = self.security_manager.clock()
        self._active_since = None
        try:
            if self._session_sound is None:
                self.alarm_manager.start_alarm()
            else:
                self.alarm_manager.start_alarm(self._session_sound)
        except Exception as error:
            self._alarm_issue("ALARM_FAILED", t_stored("event.alarm_failed"))
            logger.warning(f"Alarm başlatma hatası: {error}", exc_info=error)
            return
        # İş parçacığı başladı. Ses donanımı hataları drain_issues ile kaydedilir.
        if not self._alarm_logged:
            self._alarm_logged = True
            cause = self.EVENT_NAMES[self.security_manager.alarm_cause]
            self._log_event(
                "ALARM_STARTED", "alarm", t_stored("event.siren_started", cause=cause)
            )

    def _check_siren(self):
        if not self.security_manager.alarm_cause:
            return
        now = self.security_manager.clock()
        if self.alarm_manager.alarm_active:
            if self._active_since is None:
                self._active_since = now
            elif not self._recovered and now - self._active_since >= 2:
                self._recovered = True
                self._issue_codes.clear()
        else:
            self._active_since = None
            self._recovered = False
            if now - self._last_attempt >= 2:
                self._try_start_siren()

    def check_pin_timeout(self):
        self._on_security_event(self.security_manager.check_pin_timeout())

    def _on_security_event(self, decision):
        if not decision:
            return
        event_type = decision.event
        message = self.EVENT_NAMES[event_type]
        if event_type in ("MOTION_DETECTED", "CAMERA_OBSTRUCTED"):
            info = getattr(
                getattr(self, "motion_monitor", None), "last_trigger_info", None
            )
            if isinstance(info, str):
                message = f"{message} ({info})"
        if decision.kind == "FOLLOWUP":
            now = self.security_manager.clock()
            if now - self._followups.get(event_type, float("-inf")) < 5:
                return
            self._followups[event_type] = now
            message += f" ({t_stored('event.during_alarm')})"
        category = {"PIN_TIMEOUT": "alarm", "ALL_SENSORS_FAILED": "alarm",
                    "MONITOR_ERROR": "system"}.get(event_type, "security")
        self._log_event(event_type, category, message)
        if decision.kind == "ALARM":
            self._try_start_siren()
            self._start_photo_capture()

    # --- Guncelleme ---

    def _update_busy(self):
        controller = getattr(self, "update_controller", None)
        return controller is not None and controller.busy

    def _can_install_update(self):
        return (
            not self.closed
            and not self.security_manager.is_armed
            and self.arming_after_id is None
        )

    def check_updates(self):
        if self.update_controller is None or self.closed:
            return
        self.update_controller.check()

    def install_update(self):
        if self.update_controller is None or self._update_busy() or not self._can_install_update():
            return
        if self._audio_dialog_is_open() or self._pin_change_dialog_is_open():
            return

        release = self.update_controller.release
        if release is None:
            return

        confirmed = messagebox.askyesno(
            t("update.dialog_title"),
            t("update.confirm", tag=release.tag),
            parent=self.root,
        )
        if not confirmed:
            return

        self._log_event(
            "UPDATE_STARTED", "system", t_stored("event.update_started", tag=release.tag)
        )
        self.update_controller.install(
            can_launch=self._can_install_update,
            shutdown=self.close,
        )

    def _audio_dialog_is_open(self):
        return (
            self.audio_window is not None
            and bool(self.audio_window.winfo_exists())
        )

    def _pin_change_dialog_is_open(self):
        return (
            self.pin_change_window is not None
            and bool(self.pin_change_window.winfo_exists())
        )

    def open_pin_change(self):
        if self.closed or self.security_manager.is_armed:
            return
        if self.arming_after_id is not None or self._audio_dialog_is_open():
            return
        if self._pin_change_dialog_is_open():
            self.pin_change_window.lift()
            self.pin_change_window.focus_set()
            return
        self.pin_change_window = PinChangeWindow(self.root, self.change_pin)

    def change_pin(self, old_pin, new_pin):
        # Kaydetme aninda da koruma durumunu kontrol et.
        if self.closed or self.security_manager.is_armed or self.arming_after_id is not None:
            raise RuntimeError(t("error.pin_change_locked"))
        check_pin_strength(new_pin)
        changed = self.pin_manager.change_pin(old_pin, new_pin)
        self._log_event(
            "PIN_CHANGED" if changed else "PIN_CHANGE_FAILED",
            "auth",
            t_stored("event.pin_changed" if changed else "event.pin_change_failed"),
        )
        if changed:
            self.status_var.set(t("status.pin_changed"))
        return changed

    def open_audio_settings(self):
        if self._pin_change_dialog_is_open():
            return
        if self.closed or self.security_manager.is_armed:
            return
        if self.arming_after_id is not None:
            return
        if self._audio_dialog_is_open():
            self.audio_window.lift()
            self.audio_window.focus_set()
            return

        try:
            self.audio_window = AudioSettingsWindow(
                self.root, self.audio_manager, required=False
            )
        except Exception as error:
            messagebox.showerror(
                t("audio.error_title"), str(error), parent=self.root
            )

    def prepare_arm(self):
        if self._pin_change_dialog_is_open():
            return
        if self.closed or self.security_manager.is_armed:
            return
        if self.arming_after_id is not None or self._audio_dialog_is_open():
            return
        if self._update_busy():
            self.status_var.set(t("status.update_busy"))
            return

        try:
            if self.audio_manager.load_speaker_selection() is None:
                self.status_var.set(t("status.need_speaker"))
                self.open_audio_settings()
                return
            if not self.pin_manager.has_pin():
                self.status_var.set(t("status.no_pin"))
                return
            # Eksik veya bozuk bir PIN kaydi ile koruma baslatma.
            self.pin_manager.verify_pin("000000")
        except Exception as error:
            self.status_var.set(t("status.setup_check_failed", error=error))
            return

        # Yenilikler penceresi aciksa koruma baslarken kapat.
        try:
            if self.whats_new_window is not None:
                self.whats_new_window.close()
        except Exception:
            pass
        self.whats_new_window = None

        self.arm_button.configure(state="disabled")
        self.status_var.set(t("status.arming"))
        self.arming_after_id = self.root.after(3000, self.activate_protection)

    def restore_protection(self, after_kill=False):
        try:
            if not protection_state.read_state():
                audio_restore.finish(self.audio_manager)
                return
        except (OSError, ValueError, RecursionError):
            self._log_event(
                "PROTECTION_STATE_CORRUPT", "system", t_stored("event.protection_state_corrupt")
            )
        self.activate_protection(restoring=True, after_kill=after_kill)

    def _save_protection_state(self, armed):
        try:
            protection_state.write_state(armed)
            return True
        except OSError:
            self._log_event(
                "PROTECTION_STATE_WRITE_FAILED", "system",
                t_stored("event.protection_state_write_failed"),
            )
            return False

    # --- Bekci surec ---

    def _start_guard(self):
        self._guard_seen = False
        self._guard_failed = False
        self._next_guard_check = time.monotonic()
        self._guard_deadline = time.monotonic() + GUARD_START_SECONDS
        try:
            guard.start()
        except OSError as error:
            self._guard_unavailable(error)

    def _guard_unavailable(self, error=None):
        # Bekci acilamazsa koruma yine calisir; yalniz oldurulme korumasi eksik kalir.
        self._guard_failed = True
        logger.warning("Bekci baslatilamadi", exc_info=error)
        self._log_event("GUARD_UNAVAILABLE", "system", t_stored("event.guard_unavailable"))

    def _check_guard(self):
        now = time.monotonic()
        if getattr(self, "_guard_failed", True) or now < self._next_guard_check:
            return
        self._next_guard_check = now + GUARD_CHECK_SECONDS
        if guard.alive():
            self._guard_seen = True
        elif self._guard_seen:
            self._start_guard()
            self._fault_event("APP_KILLED")
        elif now >= self._guard_deadline:
            self._guard_unavailable()

    def alarm_after_kill(self, dead_pid, waited=0.0):
        """Bekci uygulamayi geri acti: siren PIN girilene dek calar. Iki siren ust
        uste binmesin diye once eski bekcinin bitmesini bekle."""
        if self.closed or not self.security_manager.is_armed:
            return
        if guard.alive(dead_pid) and waited < HANDOVER_SECONDS:
            self.root.after(50, self.alarm_after_kill, dead_pid, waited + 0.05)
            return
        self._fault_event("APP_KILLED")

    # --- Kapak ve uyku ---

    def _start_lid_monitor(self):
        monitor = getattr(self, "lid_monitor", None)
        if monitor is None:
            return
        try:
            monitor.start_session()
        except Exception as error:
            logger.warning("Kapak izleme baslatilamadi", exc_info=error)
            self._log_event("LID_UNAVAILABLE", "system", t_stored("event.lid_unavailable"))

    def _check_sleep(self):
        """Uykudan donuste PIN suresini baslat; sahibi PIN girer, girmezse siren calar."""
        now = time.monotonic()
        last, self._last_tick = getattr(self, "_last_tick", None), now
        if last is None or now - last < SLEEP_GAP_SECONDS:
            return
        self._log_event("SYSTEM_RESUMED", "system", t_stored("event.system_resumed"))
        self.event_router.handle_event("INPUT_DETECTED")

    def _usb_shield_error(self, error):
        self._log_event(
            "USB_SHIELD_LEASE_FAILED", "system", t_stored("event.usb_shield_lease_failed"),
        )

    def _release_usb_shield(self):
        usb_shield.release(on_error=self._usb_shield_error)

    def activate_protection(self, *, restoring=False, after_kill=False):
        try:
            self._activate_protection(restoring=restoring, after_kill=after_kill)
        except Exception:
            # Supheli durumda lease taze kalmasin: birak ve silahlanmayi geri al.
            self._release_usb_shield()
            try:
                self.security_manager.disarm()
            except Exception as cleanup_error:
                logger.warning(
                    f"Koruma kapatılırken hata: {cleanup_error}", exc_info=cleanup_error
                )
            raise

    def _activate_protection(self, *, restoring=False, after_kill=False):
        """after_kill: bekci sireni caliyor; onu susturacak PIN penceresi icin
        koruma sensorsuz ya da PIN kilitsiz de kurulur."""
        if getattr(self, "_preview", None):
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
            self._preview = None
        self.arming_after_id = None
        self.monitor_fault = False
        self._reset_alarm_session()

        self.sensor_health = {}
        self._motion_unavailable_logged = False
        self._all_failed_logged = False
        try:
            try:
                self._lock_pin_record()
            except Exception as error:
                if not after_kill:
                    raise
                logger.warning("PIN kaydi kilitlenemedi", exc_info=error)
            self.security_manager.arm()
            for name in SENSOR_NAMES:
                try:
                    self.sensor_health[name] = self._start_sensor(name)
                except Exception as error:
                    self._fail_sensor(name, error, unavailable=name == "motion")
            if not after_kill and not any(
                state in WATCHING for state in self.sensor_health.values()
            ):
                raise RuntimeError(t("status.no_sensor"))
        except Exception as error:
            self._log_event("ARM_FAILED", "system", t_stored("event.arm_failed"))
            self._unlock_pin_record()
            self.stop_monitors()
            self._release_usb_shield()
            try:
                self.security_manager.disarm()
            except Exception as cleanup_error:
                logger.warning(
                    f"Koruma kapatılırken hata: {cleanup_error}", exc_info=cleanup_error
                )
            self.arm_button.configure(state="normal")
            self.status_var.set(t("status.arm_failed", error=error))
            return

        self._last_tick = None
        self._start_lid_monitor()
        # Bekci yalniz diskte "acik" yazarsa ise yarar.
        if self._save_protection_state(True):
            self._start_guard()
        else:
            self._guard_unavailable()
        self.next_power_check = time.monotonic()
        rows = [f"{label} {HEALTH_LABELS[self.sensor_health[name]]}"
                for name, label in SENSOR_NAMES.items()]
        summary = " · ".join(rows)
        stored_summary = " · ".join(
            f"{label} {STORED_HEALTH_LABELS[self.sensor_health[name]]}"
            for name, label in STORED_SENSOR_NAMES.items()
        )
        self._log_event(
            "ARMED", "system", f"{t_stored('event.armed')}. {stored_summary}"
        )
        status = t("status.active")
        if restoring:
            status = t("event.protection_restored")
            self._log_event(
                "PROTECTION_RESTORED", "system", t_stored("event.protection_restored")
            )
        self.status_var.set(f"{status}. {summary}")
        if any(state not in WATCHING for state in self.sensor_health.values()) and self.get_arm_summary():
            try:
                self.summary_window = ArmSummaryWindow(self.root, rows, self._finish_summary)
                self.summary_deadline = time.monotonic() + SUMMARY_TIMEOUT_SECONDS
            except Exception as error:
                self.summary_window = None
                self.summary_deadline = None
                logger.warning(f"Özet penceresi açılamadı: {error}", exc_info=error)
                self._log_event(
                    "SUMMARY_FAILED", "system", t_stored("event.summary_failed")
                )
                self.root.withdraw()
        else:
            self.root.withdraw()

    def _refresh_baselines(self):
        """Ozet penceresi sirasinda kullanicinin kendi hareketi alarm sayilmasin
        diye giris ve kamera referanslarini yeniler."""
        for name in ("input", "motion"):
            if self.sensor_health.get(name) not in WATCHING:
                continue
            try:
                if name == "input":
                    self.input_monitor.start_session()
                else:
                    self.motion_monitor.reset_baseline()
                    self.sensor_health[name] = "preparing"
            except Exception as error:
                self._fail_sensor(name, error, unavailable=name == "motion")

    def _finish_summary(self, suppress):
        if getattr(self, "summary_window", None) is None:
            return
        if suppress:
            try:
                self.set_arm_summary(False)
            except OSError as error:
                logger.warning(f"Özet ayarı kaydedilemedi: {error}", exc_info=error)
        window, self.summary_window = self.summary_window, None
        self.summary_deadline = None
        try:
            window.destroy()
        except Exception as error:
            logger.warning(f"Özet penceresi kapatılamadı: {error}", exc_info=error)
        if self.security_manager.is_armed:
            self._refresh_baselines()
        self.root.withdraw()

    def _start_sensor(self, name):
        if name == "motion":
            path = self._settings_path()
            if not load_motion_enabled(path):
                return "off_disabled"
            self.motion_monitor.start_session(load_motion_sensitivity(path))
            return "active" if self.motion_monitor.is_ready else "preparing"
        monitor = getattr(self, f"{name}_monitor")
        monitor.start_session()
        if name == "power" and not monitor.enabled:
            return "off_no_battery" if monitor.previous_state is None else "off_no_adapter"
        return "active"

    def _fail_sensor(self, name, error, unavailable=False):
        self.sensor_health[name] = "failed"
        logger.warning(f"{SENSOR_NAMES[name]} izleme hatası: {error}", exc_info=error)
        monitor = getattr(self, f"{name}_monitor", None)
        if monitor is not None:
            try:
                monitor.stop_session()
            except Exception as cleanup_error:
                logger.warning(
                    f"Monitör kapatma hatası: {cleanup_error}", exc_info=cleanup_error
                )
        if unavailable:
            self._report_motion_unavailable()
        else:
            self._log_event(
                "SENSOR_FAILED", "system",
                t_stored("event.sensor_failed", sensor=STORED_SENSOR_NAMES[name]),
            )

    def _handle_delivery_failure(self, error):
        self.monitor_fault = True
        logger.warning(f"SentinelGuard izleme hatası: {error}", exc_info=error)
        self._fault_event("MONITOR_ERROR")

    def _poll_sensor(self, name):
        if name == "usb":
            self.usb_monitor.process_events()
        elif name == "power":
            if time.monotonic() >= self.next_power_check:
                self.power_monitor.check_power()
                self.next_power_check = time.monotonic() + 0.5
        elif name == "input":
            self.input_monitor.check_input()
        else:
            if self.security_manager.pin_deadline is None:
                self.motion_monitor.check_motion()
            error = self.motion_monitor.take_error()
            if error is not None:
                self._fail_sensor(name, error, unavailable=True)
            elif self.sensor_health[name] == "preparing" and self.motion_monitor.is_ready:
                self.sensor_health[name] = "active"
                self.status_var.set(t("status.motion_ready"))

    def _fault_event(self, code):
        decision = self.security_manager.handle_event(code)
        self._on_security_event(decision)
        if decision.kind != "ALARM":
            return
        try:
            self.show_pin_window()
        except Exception as error:
            logger.warning(f"PIN penceresi açılamadı: {error}", exc_info=error)

    def show_pin_window(self):
        if self.security_manager.is_armed and not self.pin_window.is_visible:
            if getattr(self, "summary_window", None) is not None:
                self.summary_window.grab_release()
            self.pin_window.show()

    def _drain_alarm_issues(self):
        try:
            drain_alarm_issues = getattr(
                getattr(self, "alarm_manager", None), "drain_issues", None
            )
            if drain_alarm_issues is not None:
                for code, message in drain_alarm_issues():
                    self._alarm_issue(code, message)
        except Exception as error:
            logger.warning(f"Alarm kayıtları işlenemedi: {error}", exc_info=error)

    def tick(self):
        if self.closed:
            return

        try:
            try:
                self._drain_photo_results()
            except Exception as error:
                logger.warning(
                    f"Fotoğraf sonuçları işlenemedi: {error}", exc_info=error
                )

            self._drain_alarm_issues()

            deadline = getattr(self, "summary_deadline", None)
            if deadline is not None and time.monotonic() >= deadline:
                self._finish_summary(False)
            if self.security_manager.is_armed:
                if self.get_usb_shield():
                    usb_shield.renew(on_error=self._usb_shield_error)
                for name in ("usb", "power", "input", "motion"):
                    if self.sensor_health.get(name) in WATCHING:
                        if name in ("input", "motion") and getattr(self, "summary_window", None) is not None:
                            continue
                        try:
                            self._poll_sensor(name)
                        except AlarmDeliveryError as error:
                            self._handle_delivery_failure(error)
                        except Exception as error:
                            self._fail_sensor(name, error, unavailable=name == "motion")
                try:
                    self._check_sleep()
                    lid = getattr(self, "lid_monitor", None)
                    if lid is not None:
                        lid.check_lid()
                    self._check_guard()
                except Exception as error:
                    self._handle_delivery_failure(error)
                if not self._all_failed_logged and not any(
                    state in WATCHING for state in self.sensor_health.values()
                ):
                    self._all_failed_logged = True
                    self._fault_event("ALL_SENSORS_FAILED")
                try:
                    self.check_pin_timeout()
                    self._check_siren()
                except Exception as error:
                    self._handle_delivery_failure(error)
            window = getattr(self, "main_window", None)
            if window is not None:
                armed = self.security_manager.is_armed
                alarm_active = armed and self.alarm_manager.alarm_active
                health = self.sensor_health if armed else self._last_sensor_health
                trigger = self.security_manager.alarm_cause if alarm_active else None
                window.set_protection_state(
                    armed, alarm_active, health,
                    "INPUT_DETECTED" if trigger == "PIN_TIMEOUT" else trigger,
                )
        finally:
            if not self.closed:
                self.root.after(50, self.tick)

    def stop_monitors(self):
        for monitor in (
            getattr(self, "motion_monitor", None),
            self.input_monitor,
            self.usb_monitor,
            self.power_monitor,
            getattr(self, "lid_monitor", None),
        ):
            if monitor is None:
                continue
            try:
                monitor.stop_session()
            except Exception as error:
                logger.warning(f"Monitör kapatma hatası: {error}", exc_info=error)

    def on_disarmed(self):
        if getattr(self, "summary_window", None) is not None:
            window, self.summary_window = self.summary_window, None
            self.summary_deadline = None
            try:
                window.destroy()
            except Exception as error:
                logger.warning(f"Özet penceresi kapatılamadı: {error}", exc_info=error)
        self._release_usb_shield()
        self._save_protection_state(False)
        self._log_event("DISARMED", "system", t_stored("event.disarmed"))
        audio_restore.finish(self.audio_manager)
        self._unlock_pin_record()
        self._drain_alarm_issues()
        self._reset_alarm_session()
        self.stop_monitors()
        self.monitor_fault = False
        failed = [SENSOR_NAMES[name] for name, state in self.sensor_health.items() if state == "failed"]
        self._last_sensor_health = {
            name: state for name, state in self.sensor_health.items()
            if state != "off_disabled"
        }
        self.sensor_health = {}
        status = t("status.disarmed")
        if failed:
            status += " " + t("status.failed_sensors", sensors=", ".join(failed))
        self.status_var.set(status)
        self.arm_button.configure(state="normal")
        self.root.deiconify()
        self.root.lift()

    def close(self):
        if self.closed:
            return

        if self.security_manager.is_armed:
            if self.security_manager.pin_deadline is None:
                self.event_router.handle_event("INPUT_DETECTED")
            self.show_pin_window()
            return

        if self.arming_after_id is not None:
            self.root.after_cancel(self.arming_after_id)
            self.arming_after_id = None

        self.closed = True
        self._release_usb_shield()
        self.stop_monitors()

        if self._audio_dialog_is_open():
            self.audio_window.destroy()
        if self._pin_change_dialog_is_open():
            self.pin_change_window.destroy()
        self.pin_window.destroy()
        self.root.destroy()
