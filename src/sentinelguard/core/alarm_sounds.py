"""Alarm nedenlerine atanan yerel PCM WAV dosyaları."""
import logging
import os
from pathlib import Path
import re
import secrets
import stat
import struct
import tempfile
import time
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
logger = logging.getLogger(__name__)
# Sahipsiz ses dosyasi bu kadar eskimeden silinmez (baska uygulama ornegi / calan ses).
ORPHAN_MIN_AGE_SECONDS = 10 * 60
_GROUP_ALT = "|".join(GROUPS)
# Yeni ad: <neden>-<32 hex>.wav; eski tasarimdaki sabit ad: <neden>.wav
_UNIQUE = re.compile(rf"^(?:{_GROUP_ALT})-[0-9a-f]{{32}}\.wav$")
_LEGACY = re.compile(rf"^(?:{_GROUP_ALT})\.wav$")


def _owned_name(group, name):
    """Ayardaki ad bu nedene ait gecerli bir ses adi mi (yol ayiraci yok)."""
    if not isinstance(name, str) or name != Path(name).name:
        return False
    return bool(_UNIQUE.match(name) or _LEGACY.match(name)) and name.split(".")[0].split("-")[0] == group


def selected_path(settings_path, group):
    sounds = _read_settings(settings_path).get("alarm_sounds")
    if group in GROUPS and isinstance(sounds, dict) and _owned_name(group, sounds.get(group)):
        path = Path(settings_path).parent / "sounds" / sounds[group]
        # Dosya yoksa ya da duz dosya degilse varsayilan siren calsin.
        if path.is_file() and not path.is_symlink():
            return path
    return None


def _is_link(path):
    """Sembolik baglanti ya da junction/reparse point mi (izlemeden bakar)."""
    try:
        if os.path.islink(path) or Path(path).is_junction():
            return True
        attrs = getattr(os.lstat(path), "st_file_attributes", 0)
        return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    except OSError:
        return True


def cleanup_orphans(settings_path):
    """Ayarin gostermedigi, yeterince eski, desene uyan .wav dosyalarini siler."""
    settings_path = Path(settings_path)
    folder = settings_path.parent / "sounds"
    with settings_store._lock_for(settings_path):
        data, corrupt = settings_store.read(settings_path)
        if corrupt or not settings_path.exists():
            return
        sounds = data.get("alarm_sounds")
        if sounds is None:
            sounds = {}
        if not isinstance(sounds, dict):
            return
        absolute = Path(os.path.abspath(folder))
        for candidate in (absolute, *absolute.parents):
            if candidate.exists() and _is_link(candidate):
                logger.warning("Ses klasoru baglanti iceriyor, temizlik atlandi: %s", candidate)
                return
        referenced = {os.path.normcase(v) for v in sounds.values() if isinstance(v, str)}
        try:
            entries = list(os.scandir(absolute))
        except OSError:
            return
        now = time.time()
        for entry in entries:
            try:
                if (
                    (_UNIQUE.match(entry.name) or _LEGACY.match(entry.name))
                    and os.path.normcase(entry.name) not in referenced
                    and entry.is_file(follow_symlinks=False)
                    and now - entry.stat(follow_symlinks=False).st_mtime >= ORPHAN_MIN_AGE_SECONDS
                ):
                    os.unlink(entry.path)
            except OSError as error:
                logger.warning("Sahipsiz ses silinemedi: %s (%s)", entry.name, error)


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


def _mark_orphaned(folder, old, keep):
    """Sahipsiz kalan eski dosyanin zaman damgasini simdiye ceker (yas bu andan sayilir)."""
    if old is None or (keep is not None and os.path.normcase(old) == os.path.normcase(keep)):
        return
    path = folder / old
    try:
        if not path.is_symlink() and path.is_file():
            os.utime(path, None)
    except OSError as error:
        logger.warning("Sahipsizlik zamani yazilamadi: %s (%s)", old, error)


def set_sound(settings_path, group, source):
    if group not in GROUPS:
        raise ValueError("Bilinmeyen alarm grubu.")
    settings_path = Path(settings_path)
    folder = settings_path.parent / "sounds"
    with settings_store._lock_for(settings_path):
        folder.mkdir(parents=True, exist_ok=True)
        new_name = None
        if source is not None:
            new_name = _store_copy(folder, group, source)

        def change(settings):
            current = settings.get("alarm_sounds")
            if not isinstance(current, dict):
                current = settings["alarm_sounds"] = {}
            old = current.get(group)
            previous.append(old if _owned_name(group, old) else None)
            if new_name is not None:
                current[group] = new_name
            else:
                current.pop(group, None)

        previous = []
        try:
            settings_store.update(settings_path, change)
        except BaseException:
            # Yalniz yeni olusturulan dosya silinir; eski ses ve ayar kalir.
            if new_name is not None:
                try:
                    (folder / new_name).unlink(missing_ok=True)
                except OSError as error:
                    logger.warning("Yeni ses silinemedi: %s (%s)", new_name, error)
            raise
        # Eski dosya hemen silinmez; sahipsiz kalir, acilis temizligi yasi dolunca siler.
        _mark_orphaned(folder, previous[-1] if previous else None, new_name)


def _store_copy(folder, group, source):
    """Kaynagi gecici dosyaya kopyalar, dogrular, benzersiz adla yerlestirir."""
    try:
        with open(source, "rb") as file:
            data = file.read(MAX_BYTES + 1)
    except OSError as error:
        raise ValueError("Seçilen WAV dosyası bulunamadı veya okunamadı.") from error
    if len(data) > MAX_BYTES:
        raise ValueError("Ses dosyası en çok 10 MB olabilir.")
    fd, temp_name = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=".part")
    temp = Path(temp_name)
    try:
        try:
            file = os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)
            raise
        with file:
            file.write(data)
        validate_pcm_wav(temp)
        while True:
            name = f"{group}-{secrets.token_hex(16)}.wav"
            final = folder / name
            if final.exists():
                continue
            try:
                # Windows'ta hedef varsa FileExistsError; mevcut dosya ezilmez.
                os.rename(temp, final)
            except FileExistsError:
                continue
            return name
    finally:
        temp.unlink(missing_ok=True)
