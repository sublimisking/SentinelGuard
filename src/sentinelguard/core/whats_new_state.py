"""Yenilikler penceresi: son gorulen surum settings.json "ui.last_seen_version".

Bu modul kendi okuma/yazmasini yapar: bozuk ya da okunamayan ayar dosyasi
asla uzerine yazilmaz (diger ayarlar silinmesin).
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from sentinelguard.core.camera_capture import default_settings_path

SECTION = "ui"
KEY = "last_seen_version"


def _path(settings_path) -> Path:
    return Path(settings_path) if settings_path else default_settings_path()


def _read_strict(path: Path):
    """Dosya yoksa {}; okunamaz/bozuk/sozluk degilse istisna firlatir."""
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("settings.json kökü sözlük değil")
    return data


def should_show_whats_new(last_seen, current: str) -> bool:
    """Kayit yoksa/gecersizse veya surum farkliysa True; esitse False."""
    if not isinstance(last_seen, str) or not last_seen.strip():
        return True
    return last_seen.strip() != current.strip()


def load_last_seen_version(settings_path: str | Path | None = None):
    try:
        section = _read_strict(_path(settings_path)).get(SECTION)
    except (OSError, ValueError, UnicodeError):
        return None
    if isinstance(section, dict) and isinstance(section.get(KEY), str):
        return section[KEY]
    return None


def save_last_seen_version(
    version: str, settings_path: str | Path | None = None
) -> bool:
    """Diger anahtarlari korur; okunamayan/bozuk dosyaya yazmaz. Basariyi dondurur."""
    path = _path(settings_path)
    tmp_name = None
    try:
        settings = _read_strict(path)
        if not isinstance(settings.get(SECTION), dict):
            settings[SECTION] = {}
        settings[SECTION][KEY] = version

        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=path.parent, prefix=path.name + ".", suffix=".tmp"
        )
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(settings, file, indent=4)
        os.replace(tmp_name, path)
        tmp_name = None
        return True
    except (OSError, ValueError, UnicodeError, TypeError) as error:
        print(f"Son görülen sürüm kaydedilemedi: {error}")
        return False
    finally:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
