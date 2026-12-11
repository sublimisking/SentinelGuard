"""Arayuz dili: assets/locales/<kod>.json dosyalarindan metin okur.

Yeni dil eklemek icin yalnizca yeni bir JSON dosyasi yeterlidir.
Sira: secili dil -> en -> tr -> anahtarin kendisi.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from pathlib import Path
import sys

from sentinelguard.core import settings_store

logger = logging.getLogger(__name__)

SETTING_SECTION = "ui"
SETTING_KEY = "language"
SYSTEM = "system"
FALLBACKS = ("en", "tr")

_catalogs: dict[str, dict[str, str]] = {}
_missing_logged: set[str] = set()
_override: str | None = None
_resolved: str | None = None


def locales_dir() -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    return root / "assets" / "locales"


def available_languages() -> list[str]:
    """Dil kodlari: locales klasorundeki JSON dosyalari (tr, en, de once)."""
    try:
        found = sorted(path.stem for path in locales_dir().glob("*.json"))
    except OSError:
        found = []
    preferred = [code for code in ("tr", "en", "de") if code in found]
    return preferred + [code for code in found if code not in preferred]


def _catalog(code: str) -> dict[str, str]:
    if code not in _catalogs:
        try:
            with open(locales_dir() / f"{code}.json", "r", encoding="utf-8") as file:
                data = json.load(file)
            if not isinstance(data, dict):
                raise ValueError("locale kokunu sozluk degil")
        except (OSError, ValueError, UnicodeError) as error:
            logger.warning("Dil dosyasi okunamadi (%s): %s", code, error)
            data = {}
        _catalogs[code] = {
            key: value for key, value in data.items() if isinstance(value, str)
        }
    return _catalogs[code]


def map_locale(name: str | None) -> str:
    """'de-DE' gibi bir yerel adini desteklenen dil koduna esler (yoksa en)."""
    primary = (name or "").replace("_", "-").split("-")[0].strip().lower()
    if primary and primary in available_languages():
        return primary
    return "en"


def _windows_ui_locale() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        langid = kernel32.GetUserDefaultUILanguage()
        buffer = ctypes.create_unicode_buffer(85)
        if kernel32.LCIDToLocaleName(langid, buffer, 85, 0):
            return buffer.value
    except (AttributeError, OSError):
        pass
    return None


def system_language(locale_name: str | None = None) -> str:
    """Windows arayuz dilini okur: de* -> de, tr* -> tr, digerleri -> en."""
    if locale_name is None:
        locale_name = _windows_ui_locale()
    if locale_name is None:
        try:
            import locale

            locale_name = locale.getlocale()[0]
        except (ValueError, TypeError):
            locale_name = None
    return map_locale(locale_name)


def read_language_setting(settings_path=None) -> str:
    path = settings_path or settings_store.default_settings_path()
    settings, _ = settings_store.read(path)
    section = settings.get(SETTING_SECTION)
    value = section.get(SETTING_KEY) if isinstance(section, dict) else None
    if isinstance(value, str) and (value == SYSTEM or value in available_languages()):
        return value
    return SYSTEM


def resolve_language(setting: str) -> str:
    if setting in available_languages():
        return setting
    return system_language()


def current_language() -> str:
    global _resolved
    if _override is not None:
        return _override
    if _resolved is None:
        try:
            _resolved = resolve_language(read_language_setting())
        except Exception as error:
            logger.warning("Dil ayari okunamadi: %s", error)
            _resolved = "en"
    return _resolved


def set_language(code: str | None) -> None:
    """Dili elle sabitler (testler icin). None: ayardan yeniden coz."""
    global _override, _resolved
    _override = code
    _resolved = None


def _lookup(code: str, key: str) -> str | None:
    return _catalog(code).get(key)


def _format(template: str, key: str, kwargs: dict) -> str:
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        logger.warning("Metin bicimlenemedi: %s", key)
        return template


def _translate(chain, key: str, kwargs: dict) -> str:
    for code in chain:
        template = _lookup(code, key)
        if template is not None:
            return _format(template, key, kwargs)
    if key not in _missing_logged:
        _missing_logged.add(key)
        logger.warning("Eksik ceviri anahtari: %s", key)
    return key


def t(key: str, **kwargs) -> str:
    """Anahtarin metnini secili dilde dondurur (str.format ile)."""
    return _translate((current_language(), *FALLBACKS), key, kwargs)


def t_in(code: str, key: str, **kwargs) -> str:
    """Belirli bir dilde metin dondurur."""
    return _translate((code, *FALLBACKS), key, kwargs)


def t_stored(key: str, **kwargs) -> str:
    """Olay gecmisine yazilan metin: dil ne olursa olsun Turkce saklanir."""
    return _translate(("tr",), key, kwargs)


def save_language_setting(value: str, settings_path=None) -> None:
    """Dil secimini settings.json icindeki ui.language alanina yazar."""
    if value != SYSTEM and value not in available_languages():
        raise ValueError(f"Desteklenmeyen dil: {value!r}")
    path = settings_path or settings_store.default_settings_path()

    def change(settings: dict) -> None:
        if not isinstance(settings.get(SETTING_SECTION), dict):
            settings[SETTING_SECTION] = {}
        settings[SETTING_SECTION][SETTING_KEY] = value

    settings_store.update(path, change)


def language_label(code: str) -> str:
    """Dil adi her zaman kendi dilinde yazilir (sistem secenegi haric)."""
    if code == SYSTEM:
        return t("language.system")
    label = _lookup(code, f"language.name.{code}")
    return label if label is not None else code


class Names(Mapping):
    """Anahtar -> i18n anahtari eslemesi; degerler okunurken cevrilir."""

    def __init__(self, keys: dict[str, str], stored: bool = False):
        self._keys = dict(keys)
        self._stored = stored

    def __getitem__(self, name):
        key = self._keys[name]
        return t_stored(key) if self._stored else t(key)

    def __iter__(self):
        return iter(self._keys)

    def __len__(self):
        return len(self._keys)
