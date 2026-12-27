"""Sirenden onceki ses ayari diskte.

Siren calarken surec oldurulurse geri yukleme kodu calismaz. Bu yuzden asil ayar
ilk siren baslarken yazilir ve sonraki sirenler onu degistirmez. Geri yuklemek
yalniz uygulamanin isidir: siren PIN ile susunca ya da uygulama koruma kapaliyken
acilinca. Bekci hicbir seyi geri yuklemez, boylece devirde iki surec yarismaz.
"""

import json
import logging
import os
from pathlib import Path

from pycaw.constants import ERole
from pycaw.pycaw import AudioUtilities

logger = logging.getLogger(__name__)

# Sirenin ayarladigi seviye. Altindaysa kullanici sesini o arada kendisi degistirmistir.
SIREN_LEVEL = 0.99


def default_path():
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "SentinelGuard" / "audio_restore.json"


def load():
    try:
        data = json.loads(default_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def remember(**values):
    """Yalniz eksik anahtarlari yazar; asil degerleri doner."""
    data = {**values, **load()}
    path = default_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(f".{os.getpid()}.tmp")
        temporary.write_text(json.dumps(data), encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        logger.warning("Ses ayari saklanamadi", exc_info=error)
    return data


def clear():
    try:
        default_path().unlink(missing_ok=True)
    except OSError as error:
        logger.warning("Ses ayari kaydi silinemedi", exc_info=error)


def _speaker(device_id):
    """Sirenin caldigi hoparlor; varsayilan cikis o arada degismis olabilir."""
    current = AudioUtilities.GetSpeakers()
    if str(current.id) == device_id:
        return current
    for device in AudioUtilities.GetAllDevices():
        if str(device.id) == device_id:
            return device
    return None


def finish(audio_manager):
    """Yarim kalan kaydi uygular. Siren calmiyorken, ana thread'den cagrilir."""
    data = load()
    if not data:
        return
    try:
        speaker = _speaker(data.get("speaker")) if "volume" in data else None
        if speaker is not None:
            volume = speaker.EndpointVolume
            if volume.GetMasterVolumeLevelScalar() >= SIREN_LEVEL:
                volume.SetMasterVolumeLevelScalar(data["volume"], None)
                volume.SetMute(data["mute"], None)
        if data.get("outputs"):
            audio_manager.previous_outputs = {
                ERole(int(role)): device for role, device in data["outputs"].items()
            }
            audio_manager.restore_previous_output()
    except Exception as error:
        # Kayit kalir, sonraki kapanista ya da acilista yeniden denenir.
        logger.warning("Sirenden onceki ses ayari geri yuklenemedi", exc_info=error)
        # Dolu kalirsa sonraki siren secili hoparlore gecmeden calar.
        audio_manager.previous_outputs = None
        return
    clear()
