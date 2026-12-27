from itertools import cycle
import logging
from pathlib import Path
import queue
import sys
import threading
import winsound

import comtypes
from pycaw.pycaw import AudioUtilities

from . import audio_restore
from .alarm_sounds import validate_pcm_wav
from .i18n import t_stored


logger = logging.getLogger(__name__)


def get_alarm_sound_path():
    """Kaynak kod ve PyInstaller paketi icin sirenin mutlak yolu."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base_path = Path(sys._MEIPASS)
    else:
        base_path = Path(__file__).resolve().parents[3]
    return base_path / "assets" / "alarm.wav"


class AlarmManager:
    STOP_TIMEOUT = 3.0

    def __init__(self, audio_manager, restore_on_stop=True):
        self.audio_manager = audio_manager
        # Bekci False verir: ses ayarini yalniz uygulama geri yukler (audio_restore).
        self.restore_on_stop = restore_on_stop
        self.alarm_active = False
        self.stop_event = threading.Event()
        self.alarm_thread = None
        self._lock = threading.Lock()
        self._issues = queue.Queue()

    def _record_issue(self, code, message):
        self._issues.put((code, message))
        logger.warning("%s: %s", code, message)

    def drain_issues(self):
        issues = []
        while True:
            try:
                issues.append(self._issues.get_nowait())
            except queue.Empty:
                return issues

    def start_alarm(self, sound_path=None):
        with self._lock:
            if (
                self.alarm_thread
                and self.alarm_thread.is_alive()
                and not self.stop_event.is_set()
            ):
                return

            self.stop_event = threading.Event()
            self.alarm_active = True

            self.alarm_thread = threading.Thread(
                target=self._play_alarm,
                args=(self.stop_event, sound_path),
                daemon=False,
                name="SentinelGuardAlarm"
            )
            try:
                self.alarm_thread.start()
            except Exception:
                self.alarm_thread = None
                self.alarm_active = False
                raise

        logger.info("Alarm başlatıldı")

    def _restore(self, action, message, *args):
        try:
            action(*args)
        except Exception:
            self._record_issue("ALARM_RESTORE_FAILED", message)
            return False
        return True

    def _play_alarm(self, stop_event, sound_path=None):
        volume = None
        old_volume = None
        old_mute = None
        monitor_volume = False
        com_initialized = False
        candidate_failures = []

        try:
            try:
                comtypes.CoInitialize()
                com_initialized = True
            except Exception:
                self._record_issue("ALARM_DEGRADED", t_stored("event.audio_init_failed"))

            if com_initialized and not stop_event.is_set():
                try:
                    self.audio_manager.switch_to_selected_speaker()
                except Exception:
                    self._record_issue(
                        "ALARM_DEGRADED", t_stored("event.speaker_switch_failed")
                    )
                else:
                    # Windows'un yeni varsayılan ses çıkışına geçmesini bekle.
                    if stop_event.wait(0.2):
                        return

                if stop_event.is_set():
                    return

                try:
                    speaker = AudioUtilities.GetSpeakers()
                    volume = speaker.EndpointVolume
                    # Onceki is parcacigi terk edildiyse bu ayarlar hala sirene
                    # ait olabilir. Cikis degisebildigi icin cihazlar arasinda
                    # eski ses seviyesi ve sessiz mod degerlerini tasima.
                    kept = audio_restore.remember(
                        volume=volume.GetMasterVolumeLevelScalar(),
                        mute=volume.GetMute(),
                        speaker=str(speaker.id),
                    )
                    old_volume, old_mute = kept["volume"], kept["mute"]
                    volume.SetMute(0, None)
                    volume.SetMasterVolumeLevelScalar(1.0, None)
                    monitor_volume = True
                except Exception:
                    self._record_issue("ALARM_DEGRADED", t_stored("event.volume_set_failed"))

            if stop_event.is_set():
                return

            wav_playing = False
            packaged = get_alarm_sound_path()
            candidates = [sound_path, packaged] if sound_path is not None else [packaged]
            for index, candidate in enumerate(candidates):
                if stop_event.is_set():
                    return
                is_custom = sound_path is not None and index == 0
                try:
                    if is_custom:
                        validate_pcm_wav(candidate)
                    elif not Path(candidate).is_file():
                        raise FileNotFoundError
                    winsound.PlaySound(
                        str(candidate), winsound.SND_FILENAME | winsound.SND_ASYNC
                        | winsound.SND_LOOP | winsound.SND_NODEFAULT
                    )
                    wav_playing = True
                    break
                except Exception as error:
                    if is_custom:
                        message = t_stored("event.custom_sound_failed")
                    elif isinstance(error, FileNotFoundError):
                        message = t_stored("event.siren_file_missing")
                    else:
                        message = t_stored("event.siren_file_failed")
                    candidate_failures.append(message)

            if candidate_failures:
                self._record_issue("ALARM_DEGRADED", ". ".join(candidate_failures))

            frequencies = cycle((2500, 1800))
            use_message_beep = False
            beep_played = False
            while not stop_event.is_set():
                if wav_playing:
                    if stop_event.wait(0.2):
                        break
                elif not use_message_beep:
                    try:
                        winsound.Beep(next(frequencies), 300)
                        beep_played = True
                    except Exception:
                        self._record_issue("ALARM_DEGRADED", t_stored("event.beep_failed"))
                        use_message_beep = True
                        continue
                    if stop_event.wait(0.05):
                        break
                else:
                    try:
                        winsound.MessageBeep()
                        beep_played = True
                    except Exception:
                        code = "ALARM_DEGRADED" if beep_played else "ALARM_FAILED"
                        self._record_issue(code, t_stored("event.system_beep_failed"))
                        break
                    if stop_event.wait(0.3):
                        break

                if monitor_volume and not stop_event.is_set():
                    try:
                        if volume.GetMute():
                            volume.SetMute(0, None)
                        if volume.GetMasterVolumeLevelScalar() < 0.99:
                            volume.SetMasterVolumeLevelScalar(1.0, None)
                    except Exception:
                        self._record_issue(
                            "ALARM_DEGRADED", t_stored("event.volume_monitor_failed")
                        )
                        monitor_volume = False

        finally:
            with self._lock:
                restore_audio = self.stop_event is stop_event

            if restore_audio:
                # Son durma kontrolunden sonra gec baslayan donguyu de durdur.
                self._restore(
                    winsound.PlaySound, t_stored("event.siren_stop_failed"), None, 0
                )
                restored = self.restore_on_stop
                if restored and old_volume is not None:
                    restored &= self._restore(
                        volume.SetMasterVolumeLevelScalar,
                        t_stored("event.volume_restore_failed"),
                        old_volume,
                        None,
                    )
                if self.restore_on_stop and old_mute is not None:
                    restored &= self._restore(
                        volume.SetMute,
                        t_stored("event.mute_restore_failed"),
                        old_mute,
                        None,
                    )
                if self.restore_on_stop and com_initialized:
                    restored &= self._restore(
                        self.audio_manager.restore_previous_output,
                        t_stored("event.output_restore_failed"),
                    )
                # Ses okunmadan durduysa eski surecten kalan kayit hala gereklidir.
                if restored and (old_volume is not None or "volume" not in audio_restore.load()):
                    audio_restore.clear()
            else:
                # winsound tek kanal kullanir. Kanali durdurmak yeni sireni keser.
                self._record_issue(
                    "ALARM_RESTORE_FAILED", t_stored("event.audio_restore_failed")
                )

            with self._lock:
                if self.stop_event is stop_event and self.alarm_thread is not None:
                    self.alarm_active = False

            if com_initialized:
                volume = None
                self._restore(comtypes.CoUninitialize, t_stored("event.audio_uninit_failed"))

            logger.info("Alarm işlemi tamamlandı")

    def stop_alarm(self):
        with self._lock:
            thread = self.alarm_thread
            if thread is None:
                return
            self.stop_event.set()

        if thread is not threading.current_thread():
            thread.join(timeout=self.STOP_TIMEOUT)
            with self._lock:
                if thread is self.alarm_thread and thread.is_alive():
                    self.alarm_thread = None
                    self.alarm_active = False
                    self._record_issue("ALARM_DEGRADED", t_stored("event.siren_stop_timeout"))
                    self._restore(winsound.PlaySound, t_stored("event.siren_stop_failed"), None, 0)
                    return

        logger.info("Alarm durdurma isteği işlendi")
