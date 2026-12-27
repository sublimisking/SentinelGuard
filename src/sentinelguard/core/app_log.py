"""Donen gunluk dosyasi: %LOCALAPPDATA%\\SentinelGuard\\logs\\sentinelguard.log

Pencereli exe'de print kaybolur. Hatalar burada kalir, bilgisayardan cikmaz.
PIN, tus icerigi ve USB cihaz kimligi yazilmaz.
"""

import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

MAX_BYTES = 1_000_000
BACKUPS = 3
FORMAT = "%(asctime)s %(process)d %(levelname)s %(name)s: %(message)s"

logger = logging.getLogger("sentinelguard")


def default_path(name="sentinelguard.log"):
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "SentinelGuard" / "logs" / name


def setup(path=None):
    """Dosyayi baglar. Acilamazsa False doner; gunluk korumayi asla durdurmaz."""
    if any(isinstance(h, RotatingFileHandler) for h in logger.handlers):
        return True
    try:
        target = default_path() if path is None else Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            target, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8"
        )
    except OSError:
        return False
    handler.setFormatter(logging.Formatter(FORMAT))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    # Dosya donerken ya da disk doluyken konsola hata basmaya calisma.
    logging.raiseExceptions = False
    sys.excepthook = lambda kind, error, trace: logger.critical(
        "Yakalanmayan hata", exc_info=(kind, error, trace)
    )
    threading.excepthook = lambda info: logger.critical(
        "Is parcaciginda yakalanmayan hata",
        exc_info=(info.exc_type, info.exc_value, info.exc_traceback),
    )
    return True


def tk_exception(kind, error, trace):
    """Tk geri cagrilarindaki hatalar sys.excepthook'a ugramaz."""
    logger.error("Arayuz hatasi", exc_info=(kind, error, trace))
