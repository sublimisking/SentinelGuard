"""SentinelGuard uygulama denetleyicisi.

Arayuz (MainWindow) ve sensor / guvenlik modulleri arasindaki baglantiyi
burada kuruyoruz. Gercek Windows kilit ekrani saglamaz.
"""

import queue
import time
from tkinter import messagebox

from sentinelguard.core.alarm_manager import AlarmManager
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
from sentinelguard.monitors.motion_monitor import MotionMonitor
from sentinelguard.monitors.power_monitor import PowerMonitor
from sentinelguard.monitors.usb_monitor import USBMonitor
from sentinelguard.ui.arm_summary_window import SUMMARY_TIMEOUT_SECONDS, ArmSummaryWindow
from sentinelguard.ui.audio_settings_window import AudioSettingsWindow
from sentinelguard.ui.main_window import MainWindow
from sentinelguard.ui.pin_window import PinWindow
from sentinelguard.ui.pin_change_window import PinChangeWindow
from sentinelguard.ui.main_window import WHATS_NEW
from sentinelguard.ui.whats_new_window import WhatsNewWindow
from sentinelguard.core.whats_new_state import (
    load_last_seen_version,
    save_last_seen_version,
    should_show_whats_new,
)
from sentinelguard.updates.version_manager import APP_VERSION


# Olay geçmişi sayfasında gösterilen olay sayısı.
RECENT_EVENT_LIMIT = 10
SENSOR_NAMES = {"power": "Güç", "usb": "USB", "input": "Giriş", "motion": "Kamera"}
ALARM_CAUSE_NAMES = {
    "POWER_DISCONNECTED": "şarj adaptörü çıkarıldı",
    "USB_CONNECTED": "USB cihazı bağlandı",
    "USB_DISCONNECTED": "USB cihazı çıkarıldı",
    "INPUT_DETECTED": "klavye veya fare müdahalesi",
    "MOTION_DETECTED": "cihaz hareketi",
    "CAMERA_OBSTRUCTED": "kamera kapatıldı",
    "PERSON_DETECTED": "kişi algılandı",
    "PIN_TIMEOUT": "PIN süresi doldu",
    "ALL_SENSORS_FAILED": "tüm sensörler kapandı",
    "MONITOR_ERROR": "sensör izleme hatası",
}
FOLLOWUP_LOG_SECONDS = 5.0
WATCHING = {"active", "preparing"}
HEALTH_LABELS = {
    "active": "✓", "preparing": "⏳ (hazırlanıyor)", "failed": "✗ (hata)",
    "off_disabled": "✗ (ayarlardan kapalı)", "off_no_battery": "✗ (batarya yok)",
    "off_no_adapter": "✗ (adaptör takılı değil)",
}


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
                    self.on_security_event(event_type)
                self.on_event()
        except Exception as error:
            raise AlarmDeliveryError(str(error)) from error
        return accepted


class SentinelGuardApp:
    """Koruma oturumu, sensor dongusu ve pencerelerin yasam dongusu."""

    SIREN_RETRY_SECONDS = 2.0

    def __init__(self, root, audio_manager, pin_manager, update_controller=None):
        self.root = root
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
        self._alarm_logged = False

        # Gecmis yazilamazsa guvenlik izlemesi durmamalidir.
        try:
            self.event_store = EventStore()
        except Exception as error:
            self.event_store = None
            print(f"Olay geçmişi başlatılamadı: {error}")

        # Kamera hatasi korumayi asla durdurmamali.
        self._photo_results = queue.Queue()
        try:
            self.camera_capture = CameraCapture()
        except Exception as error:
            self.camera_capture = None
            print(f"Kamera modülü başlatılamadı: {error}")

        self.alarm_manager = AlarmManager(audio_manager)
        self.security_manager = SecurityManager(
            self.alarm_manager,
            pin_verifier=self._verify_pin,
            alarm_starter=self._request_siren,
        )
        self.pin_window = PinWindow(
            root,
            self.security_manager,
            on_disarmed=self.on_disarmed,
        )
        self.event_router = SecurityEventRouter(
            self.security_manager,
            self.show_pin_window,
            on_security_event=self._on_security_event,
        )

        self.power_monitor = PowerMonitor(self.event_router)
        self.usb_monitor = USBMonitor(self.event_router)
        self.input_monitor = InputMonitor(self.event_router)
        # Kaldirma alarmi hatasi korumayi asla durdurmamali.
        self._motion_unavailable_logged = False
        try:
            self.motion_monitor = MotionMonitor(self.event_router)
        except Exception as error:
            self.motion_monitor = None
            print(f"Hareket izleme başlatılamadı: {error}")

        self.main_window = MainWindow(
            root,
            on_arm=self.prepare_arm,
            on_audio_settings=self.open_audio_settings,
            on_pin_change=self.open_pin_change,
            on_get_events=self.get_recent_events,
            on_get_last_alarm=self.get_last_alarm,
            on_request_pin=self.show_pin_window,
            on_list_photos=self.list_photos,
            on_delete_photo=self.delete_photo,
            on_get_arm_summary=self.get_arm_summary,
            on_set_arm_summary=self.set_arm_summary,
            on_get_camera_enabled=self.get_camera_enabled,
            on_set_camera_enabled=self.set_camera_enabled,
            on_get_motion_settings=self.get_motion_settings,
            on_set_motion_settings=self.set_motion_settings,
            on_check_update=self.check_updates if update_controller else None,
            on_install_update=self.install_update if update_controller else None,
        )
        # Eski kodun ve testlerin kullanabildigi isimler.
        self.dashboard = self.main_window
        self.status_var = self.main_window.status_var
        self.arm_button = self.main_window.arm_button

        root.protocol("WM_DELETE_WINDOW", self.close)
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
        store = getattr(self, "event_store", None)
        if store is None:
            return
        try:
            if repeating:
                store.add_repeating(code, category, message)
            else:
                store.add(code, category, message, photo_path=photo_path)
        except Exception as error:
            print(f"Olay kaydı yazılamadı: {error}")

    def get_recent_events(self):
        store = getattr(self, "event_store", None)
        if store is None:
            raise RuntimeError("Olay geçmişi kullanılamıyor.")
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
                self.root, APP_VERSION, WHATS_NEW
            )
            # Yalnizca pencere basariyla olustuysa kaydet.
            save_last_seen_version(APP_VERSION, settings_path)
        except Exception as error:
            print(f"Yenilikler penceresi açılamadı: {error}")

    # --- Alarm fotografi ---

    def _settings_path(self):
        return getattr(self.audio_manager, "settings_path", None)

    def get_arm_summary(self):
        ui = _read_settings(self._settings_path() or default_settings_path()).get("ui")
        return not isinstance(ui, dict) or ui.get("show_arm_summary") is not False

    def set_arm_summary(self, enabled):
        save_setting("ui", "show_arm_summary", enabled, self._settings_path())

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
            "Kaldırma alarmı kapalı, kamera açılamadı",
        )

    def list_photos(self):
        camera = getattr(self, "camera_capture", None)
        if camera is None:
            return []
        return camera.list_photos()

    def delete_photo(self, path):
        camera = getattr(self, "camera_capture", None)
        if camera is None:
            raise RuntimeError("Kamera modülü kullanılamıyor.")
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
                    on_done(None, "kamera görüntüsü hazır değil")
                else:
                    camera.capture_async(on_done, frame=frame)
            else:
                camera.capture_async(on_done)
        except Exception as error:
            self._log_event("PHOTO_FAILED", "system", "Kamera başlatılamadı")
            print(f"Kamera hatası: {error}")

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
                    "Kamera fotoğrafı kaydedildi", photo_path=path,
                )
            else:
                self._log_event(
                    "PHOTO_FAILED", "system",
                    f"Fotoğraf çekilemedi: {error}",
                )

    def _verify_pin(self, pin):
        # PIN degerini asla kayda yazma.
        try:
            verified = self.pin_manager.verify_pin(pin)
        except Exception:
            self._log_event("PIN_ERROR", "auth", "PIN doğrulama hatası")
            raise

        # Art arda yanlis denemeler tek satirda sayilir; gecmisi doldurmaz.
        self._log_event(
            "PIN_ACCEPTED" if verified else "PIN_REJECTED",
            "auth",
            "Doğru PIN girildi" if verified else "Yanlış PIN denemesi",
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
                print(f"PIN kaydı serbest bırakılamadı: {error}")

    def _now(self):
        return getattr(self, "_retry_clock", time.monotonic)()

    def _request_siren(self, cause):
        """Siren istegini siraya alir (ilk neden kalir); baslatma kayittan sonra."""
        if getattr(self, "_siren_pending", None) is None:
            self._siren_pending = cause

    def _start_pending_siren(self):
        """Sirenin tek baslatma yeri; olay kaydi yazildiktan sonra cagrilir.

        Fotograf ilk alarm nedeninde bir kez cekilir; son denemeden itibaren
        SIREN_RETRY_SECONDS dolmadan yeniden denenmez. Istisna atmaz.
        """
        cause = getattr(self, "_siren_pending", None)
        if cause is None:
            return
        self._siren_pending = None
        self._capture_photo_once()
        now = self._now()
        if now < getattr(self, "_siren_retry_at", 0.0):
            return
        self._siren_retry_at = now + self.SIREN_RETRY_SECONDS
        try:
            self.alarm_manager.start_alarm()
        except Exception as error:
            print(f"Alarm başlatma hatası: {error}")
            self._log_alarm_issue("ALARM_FAILED", "system", "Siren başlatılamadı")
            return
        trigger = "INPUT_DETECTED" if cause == "PIN_TIMEOUT" else cause
        self._record_alarm_start(trigger, cause)

    def _log_alarm_issue(self, code, category, message):
        # Basarisizlik kodlari tek kumede tekillestirilir (baslatma + calma).
        seen = getattr(self, "_logged_issue_codes", None)
        if seen is None:
            seen = self._logged_issue_codes = set()
        if code not in seen:
            seen.add(code)
            self._log_event(code, category, message)

    def _capture_photo_once(self):
        # Fotograf yalniz ilk alarm nedeninde, bir kez cekilir.
        if getattr(self, "_photo_started", False):
            return
        self._photo_started = True
        self._start_photo_capture()

    def _record_alarm_start(self, trigger=None, cause=None):
        if getattr(self, "_alarm_logged", False):
            return
        cause = cause if cause is not None else trigger
        first = getattr(getattr(self, "security_manager", None), "alarm_cause", None)
        if isinstance(first, str):
            cause = first
        # ALARM_STARTED = start_alarm istisnasiz dondu (ilk basarili baslatma);
        # ses hatalari drain_issues ile ayri kaydedilir.
        self._alarm_logged = True
        self._alarm_trigger = trigger
        message = "Siren başlatıldı"
        if cause is not None:
            message += f": {ALARM_CAUSE_NAMES.get(cause, cause)}"
        self._log_event("ALARM_STARTED", "alarm", message)

    def _on_security_event(self, event_type):
        names = {
            "POWER_DISCONNECTED": "Şarj adaptörü çıkarıldı",
            "USB_CONNECTED": "USB cihazı bağlandı",
            "USB_DISCONNECTED": "USB cihazı çıkarıldı",
            "INPUT_DETECTED": "Klavye veya fare müdahalesi algılandı",
            "MOTION_DETECTED": "Cihaz hareketi algılandı",
            "CAMERA_OBSTRUCTED": "Kamera kapatıldı (lens örtüldü)",
            "PERSON_DETECTED": "Kişi algılandı",
        }
        message = names.get(event_type, event_type)
        if event_type in ("MOTION_DETECTED", "CAMERA_OBSTRUCTED"):
            info = getattr(
                getattr(self, "motion_monitor", None), "last_trigger_info", None
            )
            if isinstance(info, str):
                message = f"{message} ({info})"
        if getattr(getattr(self, "security_manager", None), "last_event_followup", False) is True:
            # Siren calarken gelen olay: kaydedilir (5 sn'de bir), alarm baslatmaz.
            last = getattr(self, "_followup_logged_at", None)
            if last is None:
                last = self._followup_logged_at = {}
            now = self._now()
            if now - last.get(event_type, -FOLLOWUP_LOG_SECONDS) >= FOLLOWUP_LOG_SECONDS:
                last[event_type] = now
                self._log_event(event_type, "security", f"{message} (alarm sırasında)")
            return
        self._log_event(event_type, "security", message)
        self._start_pending_siren()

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
        if self.update_controller is None or not self._can_install_update():
            return
        if self._audio_dialog_is_open() or self._pin_change_dialog_is_open():
            return

        release = self.update_controller.release
        if release is None:
            return

        confirmed = messagebox.askyesno(
            "Güncelleme",
            f"{release.tag} indirilip kurulacak.\n"
            "SentinelGuard kurulum sırasında kapanır ve sonra tekrar açılır.\n\n"
            "Devam edilsin mi?",
            parent=self.root,
        )
        if not confirmed:
            return

        self._log_event("UPDATE_STARTED", "system", f"{release.tag} güncellemesi başlatıldı")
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
            raise RuntimeError("PIN değiştirmek için korumanın kapalı olması gerekir.")
        check_pin_strength(new_pin)
        changed = self.pin_manager.change_pin(old_pin, new_pin)
        self._log_event(
            "PIN_CHANGED" if changed else "PIN_CHANGE_FAILED",
            "auth",
            "PIN değiştirildi" if changed else "PIN değiştirme denemesi başarısız",
        )
        if changed:
            self.status_var.set("PIN başarıyla değiştirildi. Koruma kapalı.")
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
                "Ses Ayarları Hatası", str(error), parent=self.root
            )

    def prepare_arm(self):
        if self._pin_change_dialog_is_open():
            return
        if self.closed or self.security_manager.is_armed:
            return
        if self.arming_after_id is not None or self._audio_dialog_is_open():
            return
        if self._update_busy():
            self.status_var.set("Güncelleme sürüyor. Bitince korumayı açın.")
            return

        try:
            if self.audio_manager.load_speaker_selection() is None:
                self.status_var.set("Önce alarm hoparlörünü seçmelisiniz.")
                self.open_audio_settings()
                return
            if not self.pin_manager.has_pin():
                self.status_var.set("PIN kaydı bulunamadı. Koruma açılamaz.")
                return
            # Eksik veya bozuk bir PIN kaydi ile koruma baslatma.
            self.pin_manager.verify_pin("000000")
        except Exception as error:
            self.status_var.set(f"Kurulum kontrolü başarısız: {error}")
            return

        # Yenilikler penceresi aciksa koruma baslarken kapat.
        try:
            if self.whats_new_window is not None:
                self.whats_new_window.close()
        except Exception:
            pass
        self.whats_new_window = None

        self.arm_button.configure(state="disabled")
        self.status_var.set("3 saniye sonra koruma başlayacak.")
        self.arming_after_id = self.root.after(3000, self.activate_protection)

    def activate_protection(self):
        self.arming_after_id = None
        self.monitor_fault = False
        self._alarm_logged = False
        self._photo_started = False

        self.sensor_health = {}
        self._motion_unavailable_logged = False
        self._all_failed_logged = False
        try:
            self._lock_pin_record()
            self.security_manager.arm()
            for name in SENSOR_NAMES:
                try:
                    self.sensor_health[name] = self._start_sensor(name)
                except Exception as error:
                    self._fail_sensor(name, error, unavailable=name == "motion")
            if not any(state in WATCHING for state in self.sensor_health.values()):
                raise RuntimeError("Hiçbir sensör başlatılamadı.")
        except Exception as error:
            self._log_event("ARM_FAILED", "system", "Koruma başlatılamadı")
            self._unlock_pin_record()
            self.stop_monitors()
            try:
                self.security_manager.disarm()
            except Exception as cleanup_error:
                print(f"Koruma kapatılırken hata: {cleanup_error}")
            self.arm_button.configure(state="normal")
            self.status_var.set(f"Koruma başlatılamadı: {error}")
            return

        self.next_power_check = time.monotonic()
        rows = [f"{label} {HEALTH_LABELS[self.sensor_health[name]]}"
                for name, label in SENSOR_NAMES.items()]
        summary = " · ".join(rows)
        self._log_event("ARMED", "system", f"Koruma etkinleştirildi. {summary}")
        self.status_var.set(f"Koruma aktif. {summary}")
        if any(state not in WATCHING for state in self.sensor_health.values()) and self.get_arm_summary():
            try:
                self.summary_window = ArmSummaryWindow(self.root, rows, self._finish_summary)
                self.summary_deadline = time.monotonic() + SUMMARY_TIMEOUT_SECONDS
            except Exception as error:
                self.summary_window = None
                self.summary_deadline = None
                print(f"Özet penceresi açılamadı: {error}")
                self._log_event("SUMMARY_FAILED", "system", "Sensör özeti gösterilemedi")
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
                print(f"Özet ayarı kaydedilemedi: {error}")
        window, self.summary_window = self.summary_window, None
        self.summary_deadline = None
        try:
            window.destroy()
        except Exception as error:
            print(f"Özet penceresi kapatılamadı: {error}")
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
        print(f"{SENSOR_NAMES[name]} izleme hatası: {error}")
        monitor = getattr(self, f"{name}_monitor", None)
        if monitor is not None:
            try:
                monitor.stop_session()
            except Exception as cleanup_error:
                print(f"Monitör kapatma hatası: {cleanup_error}")
        if unavailable:
            self._report_motion_unavailable()
        else:
            self._log_event("SENSOR_FAILED", "system", f"{SENSOR_NAMES[name]} izleme hata nedeniyle kapatıldı")

    def _handle_delivery_failure(self, error):
        if self.monitor_fault:
            return
        self.monitor_fault = True
        print(f"SentinelGuard izleme hatası: {error}")
        self._log_event("MONITOR_ERROR", "system", "Sensör izleme hatası")
        self._start_fault_alarm("MONITOR_ERROR")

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
                self.status_var.set("Koruma aktif. Kaldırma alarmı hazır.")

    def _retry_siren(self):
        now = self._now()
        # Kararli toparlanma: siren en az SIREN_RETRY_SECONDS kesintisiz aktif.
        if getattr(getattr(self, "alarm_manager", None), "alarm_active", False):
            since = getattr(self, "_siren_ok_since", None)
            if since is None:
                self._siren_ok_since = now
            elif now - since >= self.SIREN_RETRY_SECONDS:
                self._logged_issue_codes = set()
        else:
            self._siren_ok_since = None
        # Hiz siniri _request_siren icinde (son denemeden itibaren).
        self.security_manager.retry_alarm()
        self._start_pending_siren()

    def _start_fault_alarm(self, cause):
        try:
            self.security_manager.start_fault_alarm(cause)
            self._start_pending_siren()
        except Exception as error:
            print(f"Alarm başlatma hatası: {error}")
        try:
            self.show_pin_window()
        except Exception as error:
            print(f"PIN penceresi açılamadı: {error}")

    def show_pin_window(self):
        if self.security_manager.is_armed and not self.pin_window.is_visible:
            if getattr(self, "summary_window", None) is not None:
                self.summary_window.grab_release()
            self.pin_window.show()

    def tick(self):
        if self.closed:
            return

        try:
            try:
                self._drain_photo_results()
            except Exception as error:
                print(f"Fotoğraf sonuçları işlenemedi: {error}")

            try:
                drain_alarm_issues = getattr(
                    getattr(self, "alarm_manager", None), "drain_issues", None
                )
                if drain_alarm_issues is not None:
                    for code, message in drain_alarm_issues():
                        self._log_alarm_issue(code, "alarm", message)
            except Exception as error:
                print(f"Alarm kayıtları işlenemedi: {error}")

            deadline = getattr(self, "summary_deadline", None)
            if deadline is not None and time.monotonic() >= deadline:
                self._finish_summary(False)
            if self.security_manager.is_armed:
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
                if not self._all_failed_logged and not any(
                    state in WATCHING for state in self.sensor_health.values()
                ):
                    self._all_failed_logged = True
                    self._log_event("ALL_SENSORS_FAILED", "alarm", "Tüm etkin sensörler kapandı")
                    self._start_fault_alarm("ALL_SENSORS_FAILED")
                self._retry_siren()
                try:
                    if self.security_manager.check_pin_timeout():
                        self._log_event("PIN_TIMEOUT", "alarm", "PIN süresi doldu")
                        self._start_pending_siren()
                except Exception as error:
                    self._handle_delivery_failure(error)
            window = getattr(self, "main_window", None)
            if window is not None:
                armed = self.security_manager.is_armed
                alarm_active = armed and self.alarm_manager.alarm_active
                health = self.sensor_health if armed else self._last_sensor_health
                window.set_protection_state(
                    armed, alarm_active, health,
                    getattr(self, "_alarm_trigger", None) if alarm_active else None,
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
        ):
            if monitor is None:
                continue
            try:
                monitor.stop_session()
            except Exception as error:
                print(f"Monitör kapatma hatası: {error}")

    def on_disarmed(self):
        if getattr(self, "summary_window", None) is not None:
            window, self.summary_window = self.summary_window, None
            self.summary_deadline = None
            try:
                window.destroy()
            except Exception as error:
                print(f"Özet penceresi kapatılamadı: {error}")
        self._log_event("DISARMED", "system", "Koruma PIN ile kapatıldı")
        self._unlock_pin_record()
        self._alarm_logged = False
        self._photo_started = False
        self._logged_issue_codes = set()
        self._followup_logged_at = {}
        self._siren_retry_at = 0.0
        self._siren_ok_since = None
        self.stop_monitors()
        self.monitor_fault = False
        failed = [SENSOR_NAMES[name] for name, state in self.sensor_health.items() if state == "failed"]
        self._last_sensor_health = {
            name: state for name, state in self.sensor_health.items()
            if state != "off_disabled"
        }
        self.sensor_health = {}
        status = "Koruma kapatıldı."
        if failed:
            status += " Oturumda kapanan sensör: " + ", ".join(failed)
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
        self.stop_monitors()

        if self._audio_dialog_is_open():
            self.audio_window.destroy()
        if self._pin_change_dialog_is_open():
            self.pin_change_window.destroy()
        self.pin_window.destroy()
        self.root.destroy()
