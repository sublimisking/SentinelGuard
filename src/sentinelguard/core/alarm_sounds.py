"""Alarm nedenlerine atanan yerel PCM WAV dosyaları."""
import json
from pathlib import Path
import struct
import tempfile
import wave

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
    settings = _read_settings(settings_path)
    sounds = settings.get("alarm_sounds")
    if not isinstance(sounds, dict):
        sounds = {}
    settings["alarm_sounds"] = sounds
    dest.parent.mkdir(parents=True, exist_ok=True)
    staged = None
    config = None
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
            sounds[group] = dest.name
        else:
            sounds.pop(group, None)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=settings_path.parent, delete=False) as file:
            config = Path(file.name)
            json.dump(settings, file, indent=4)
        if staged:
            staged.replace(dest)
        config.replace(settings_path)
        if source is None:
            dest.unlink(missing_ok=True)
    finally:
        for path in (staged, config):
            if path:
                path.unlink(missing_ok=True)
