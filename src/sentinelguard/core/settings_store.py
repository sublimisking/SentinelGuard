"""settings.json icin ortak, atomik ve surec ici kilitli okuma/yazma."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading

_guard = threading.Lock()
_locks: dict[str, threading.RLock] = {}


def local_base() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return Path.home() / "AppData" / "Local" / "SentinelGuard"
    return Path(base) / "SentinelGuard"


def default_settings_path() -> Path:
    return local_base() / "settings.json"


def _lock_for(path: Path) -> threading.RLock:
    key = os.path.normcase(os.path.abspath(path))
    with _guard:
        return _locks.setdefault(key, threading.RLock())


def read(path: str | Path) -> tuple[dict, bool]:
    """(ayarlar, bozuk_mu). Dosya yoksa ({}, False); bozuk/dict degilse ({}, True)."""
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return {}, False
    except (OSError, ValueError, UnicodeError):
        return {}, True
    if not isinstance(data, dict):
        return {}, True
    return data, False


def backup_corrupt(path: Path) -> Path:
    backup = path.with_name(path.name + ".bak")
    if backup.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(f"{path.name}.{stamp}.bak")
        counter = 1
        while backup.exists():
            backup = path.with_name(f"{path.name}.{stamp}-{counter}.bak")
            counter += 1
    shutil.copy2(path, backup)
    return backup


def update(path: str | Path, fn, refuse_corrupt: bool = False) -> dict:
    """Kilit altinda okur, fn(settings) ile degistirir, atomik yazar.

    Dosya bozuksa yazmadan once .bak yedegi alinir. fn sozlugu yerinde
    degistirmeli (ya da yeni sozluk dondurebilir). refuse_corrupt=True ise
    bozuk dosyada ValueError firlatir ve hicbir sey yazmaz.
    """
    path = Path(path)
    with _lock_for(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        settings, corrupt = read(path)
        if corrupt:
            if refuse_corrupt:
                raise ValueError("settings.json bozuk; yazilmadi")
            backup_corrupt(path)
        result = fn(settings)
        if isinstance(result, dict):
            settings = result
        fd, temp_path = tempfile.mkstemp(
            prefix=".settings-", suffix=".tmp", dir=path.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(settings, file, indent=4)
            os.replace(temp_path, path)
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)
        return settings
