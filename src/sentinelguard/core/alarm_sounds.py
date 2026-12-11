"""Alarm nedenlerine atanan yerel PCM WAV dosyaları."""
from pathlib import Path
import shutil
import struct
import tempfile
import wave

from . import settings_store
from .camera_capture import _read_settings

GROUPS = {
    "usb": "USB aygıtı",
    "power": "Şarj kablosu",
    "motion": "Hareket",
    "camera": "Kamera kapatıldı",
    "pin": "PIN süresi doldu",
    "sensor": "Sensör arızası",
}
CAUSE_GROUP = {
    "USB_CONNECTED": "usb", "USB_DISCONNECTED": "usb",
    "POWER_DISCONNECTED": "power", "MOTION_DETECTED": "motion",
    "CAMERA_OBSTRUCTED": "camera", "PIN_TIMEOUT": "pin",
    "ALL_SENSORS_FAILED": "sensor", "MONITOR_ERROR": "sensor",
}
MAX_BYTES = 10 * 1024 * 1024


def selected_path(settings_path, group):
    sounds = _read_settings(settings_path).get("alarm_sounds")
    if group in GROUPS and isinstance(sounds, dict) and sounds.get(group) == f"{group}.wav":
        return Path(settings_path).parent / "sounds" / sounds[group]
    return None


def duration(path):
    with wave.open(str(path), "rb") as wav:
        return wav.getnframes() / wav.getframerate()


def validate_pcm_wav(path):
    if Path(path).stat().st_size > MAX_BYTES:
        raise ValueError("Ses dosyası en çok 10 MB olabilir.")
    try:
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            if wav.getcomptype() != "NONE" or frames <= 0 or wav.getframerate() <= 0:
                raise wave.Error()
            if frames > 300 * wav.getframerate():
                raise ValueError("Ses dosyası en çok 5 dakika olabilir.")
            size = frames * wav.getnchannels() * wav.getsampwidth()
            if size > MAX_BYTES or len(wav.readframes(frames)) != size:
                raise wave.Error()
    except (wave.Error, EOFError, struct.error) as error:
        raise ValueError("Geçerli, sıkıştırılmamış bir PCM WAV dosyası seçin.") from error


def set_sound(settings_path, group, source):
    if group not in GROUPS:
        raise ValueError("Bilinmeyen alarm grubu.")
    settings_path = Path(settings_path)
    dest = settings_path.parent / "sounds" / f"{group}.wav"
    sounds = _read_settings(settings_path).get("alarm_sounds")
    if not isinstance(sounds, dict):
        sounds = {}
    dest.parent.mkdir(parents=True, exist_ok=True)
    stale = dest.with_name(dest.name + ".undo")
    if stale.exists():
        # Onceki basarisiz denemeden kalan .undo eski WAV'in tek kopyasi olabilir:
        # once geri yukle; olmazsa yeni islemi reddet, yedege dokunma.
        try:
            stale.replace(dest)
        except OSError as error:
            raise OSError(
                "Onceki alarm sesi yedegi geri yuklenemedi; islem reddedildi."
            ) from error
    staged = None
    try:
        if source is not None:
            try:
                with open(source, "rb") as file:
                    data = file.read(MAX_BYTES + 1)
            except OSError as error:
                raise ValueError("Seçilen WAV dosyası bulunamadı veya okunamadı.") from error
            if len(data) > MAX_BYTES:
                raise ValueError("Ses dosyası en çok 10 MB olabilir.")
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as file:
                staged = Path(file.name)
                file.write(data)
            validate_pcm_wav(staged)
            if sounds.get(group) == dest.name:
                staged.replace(dest)
                return

        def change(settings):
            current = settings.get("alarm_sounds")
            if not isinstance(current, dict):
                current = settings["alarm_sounds"] = {}
            if source is not None:
                current[group] = dest.name
            else:
                current.pop(group, None)

        backup = dest.with_name(dest.name + ".undo")
        had_backup = False
        if staged:
            try:
                if dest.exists():
                    had_backup = True
                    shutil.copy2(dest, backup)
                staged.replace(dest)
            except Exception:
                # Erken hata: orijinal WAV yerinde, kismi yedek temizlenir.
                if had_backup and dest.exists():
                    backup.unlink(missing_ok=True)
                raise
        try:
            settings_store.update(settings_path, change)
        except Exception:
            if staged:
                if had_backup:
                    # Geri yukleme basarisiz olursa .undo korunur ve hata yukselir.
                    backup.replace(dest)
                else:
                    dest.unlink(missing_ok=True)
            if had_backup:
                backup.unlink(missing_ok=True)
            raise
        if had_backup:
            try:
                backup.unlink(missing_ok=True)
            except OSError:
                pass
        if source is None:
            dest.unlink(missing_ok=True)
    finally:
        for path in (staged,):
            if path:
                path.unlink(missing_ok=True)
