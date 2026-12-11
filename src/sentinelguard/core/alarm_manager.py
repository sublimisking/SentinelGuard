from itertools import cycle
import logging
from pathlib import Path
import queue
import sys
import threading
import winsound

import comtypes
from pycaw.pycaw import AudioUtilities

from .alarm_sounds import validate_pcm_wav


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

    def __init__(self, audio_manager):
        self.audio_manager = audio_manager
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
                self._record_issue("ALARM_DEGRADED", "Ses sistemi başlatılamadı")

            if com_initialized and not stop_event.is_set():
                try:
                    self.audio_manager.switch_to_selected_speaker()
                except Exception:
                    self._record_issue(
                        "ALARM_DEGRADED", "Seçilen hoparlöre geçilemedi"
                    )
                else:
                    # Windows'un yeni varsayılan ses çıkışına geçmesini bekle.
                    if stop_event.wait(0.2):
                        return

                if stop_event.is_set():
                    return

                try:
                    volume = AudioUtilities.GetSpeakers().EndpointVolume
                    # Onceki is parcacigi terk edildiyse bu ayarlar hala sirene
                    # ait olabilir. Cikis degisebildigi icin cihazlar arasinda
                    # eski ses seviyesi ve sessiz mod degerlerini tasima.
                    old_volume = volume.GetMasterVolumeLevelScalar()
                    old_mute = volume.GetMute()
                    volume.SetMute(0, None)
                    volume.SetMasterVolumeLevelScalar(1.0, None)
                    monitor_volume = True
                except Exception:
                    self._record_issue("ALARM_DEGRADED", "Siren sesi ayarlanamadı")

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
                        message = "Özel alarm sesi çalınamadı"
                    elif isinstance(error, FileNotFoundError):
                        message = "Siren dosyası bulunamadı"
                    else:
                        message = "Siren dosyası çalınamadı"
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
                        self._record_issue("ALARM_DEGRADED", "Yedek bip çalınamadı")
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
                        self._record_issue(code, "Sistem uyarı sesi çalınamadı")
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
                            "ALARM_DEGRADED", "Siren sesi izlenemedi"
                        )
                        monitor_volume = False

        finally:
            with self._lock:
                restore_audio = self.stop_event is stop_event

            if restore_audio:
                # Son durma kontrolunden sonra gec baslayan donguyu de durdur.
                self._restore(
                    winsound.PlaySound, "Siren durdurulamadı", None, 0
                )
                if old_volume is not None:
                    self._restore(
                        volume.SetMasterVolumeLevelScalar,
                        "Ses seviyesi geri yüklenemedi",
                        old_volume,
                        None,
                    )
                if old_mute is not None:
                    self._restore(
                        volume.SetMute,
                        "Sessiz mod geri yüklenemedi",
                        old_mute,
                        None,
                    )
                if com_initialized:
                    self._restore(
                        self.audio_manager.restore_previous_output,
                        "Ses çıkışı geri yüklenemedi",
                    )
            else:
                # winsound tek kanal kullanir. Kanali durdurmak yeni sireni keser.
                self._record_issue(
                    "ALARM_RESTORE_FAILED", "Ses ayarları geri yüklenemedi"
                )

            with self._lock:
                if self.stop_event is stop_event and self.alarm_thread is not None:
                    self.alarm_active = False

            if com_initialized:
                volume = None
                self._restore(comtypes.CoUninitialize, "Ses sistemi kapatılamadı")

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
                    self._record_issue("ALARM_DEGRADED", "Siren zamanında durmadı")
                    self._restore(winsound.PlaySound, "Siren durdurulamadı", None, 0)
                    return

        logger.info("Alarm durdurma isteği işlendi")
