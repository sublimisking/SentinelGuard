"""Sirenden onceki ses ayari diskte.

Siren calarken surec oldurulurse geri yukleme kodu calismaz. Sireni devralan
surec o anki %100 sesi "eski ayar" sanmasin diye asil ayar burada durur.
"""

import json
import logging
import os
import time
from pathlib import Path

logger = logging.getLogger(__name__)

# Daha eski kayit unutulmustur; kullanici sesini o arada degistirmis olabilir.
MAX_AGE_SECONDS = 12 * 60 * 60


def default_path():
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "SentinelGuard" / "audio_restore.json"


def load():
    path = default_path()
    try:
        if time.time() - path.stat().st_mtime > MAX_AGE_SECONDS:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def remember(**values):
    """Onceki surecten kalan degerleri korur, yalniz eksikleri yazar; gecerli olani doner."""
    data = {**values, **{key: value for key, value in load().items() if key in values}}
    merged = {**load(), **data}
    path = default_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(f".{os.getpid()}.tmp")
        temporary.write_text(json.dumps(merged), encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        logger.warning("Ses ayari saklanamadi", exc_info=error)
    return data


def clear():
    try:
        default_path().unlink(missing_ok=True)
    except OSError as error:
        logger.warning("Ses ayari kaydi silinemedi", exc_info=error)
