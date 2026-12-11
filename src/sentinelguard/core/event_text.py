"""Olay gecmisi metinlerini goruntuleme sirasinda secili dile cevirir.

Olay metni veritabanina Turkce yazilir (sema degismez). Gosterirken bilinen
Turkce kaliplar tr.json'daki event./sensor./health. anahtarlariyla eslesir ve
secili dile cevrilir. Taninmayan (eski ya da beklenmedik) metin oldugu gibi
gosterilir.
"""

from __future__ import annotations

import re

from sentinelguard.core import i18n

_VOCAB_PREFIXES = ("event.", "sensor.", "health.")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_REPEAT = re.compile(r"(.*) \(×(\d+)\)", re.DOTALL)
_TRAILING_PAREN = re.compile(r"(.*) \(([^()]*)\)", re.DOTALL)

_index: tuple[dict[str, str], list[tuple[re.Pattern, str]], list[str]] | None = None


def _build():
    global _index
    if _index is not None:
        return _index
    exact: dict[str, str] = {}
    templates: list[tuple[re.Pattern, str]] = []
    sensors: list[str] = []
    for key, text in i18n._catalog("tr").items():
        if not key.startswith(_VOCAB_PREFIXES):
            continue
        if _PLACEHOLDER.search(text):
            pieces = _PLACEHOLDER.split(text)
            pattern = ""
            for position, piece in enumerate(pieces):
                if position % 2:
                    pattern += f"(?P<{piece}>.+?)"
                else:
                    pattern += re.escape(piece)
            templates.append((re.compile(pattern, re.DOTALL), key))
        else:
            exact.setdefault(text, key)
            if key.startswith("sensor."):
                sensors.append(text)
    _index = (exact, templates, sensors)
    return _index


def reset_cache() -> None:
    global _index
    _index = None


def _localize(text: str) -> str:
    exact, templates, sensors = _build()

    repeat = _REPEAT.fullmatch(text)
    if repeat:
        return f"{_localize(repeat.group(1))} (×{repeat.group(2)})"

    key = exact.get(text)
    if key:
        return i18n.t(key)

    for pattern, template_key in templates:
        match = pattern.fullmatch(text)
        if match:
            values = {name: _localize(value) for name, value in match.groupdict().items()}
            return i18n.t(template_key, **values)

    if " · " in text:
        return " · ".join(_localize(part) for part in text.split(" · "))

    for sensor in sensors:
        prefix = sensor + " "
        if text.startswith(prefix) and text[len(prefix):] in exact:
            return f"{_localize(sensor)} {_localize(text[len(prefix):])}"

    paren = _TRAILING_PAREN.fullmatch(text)
    if paren:
        base, inner = _localize(paren.group(1)), _localize(paren.group(2))
        if base != paren.group(1) or inner != paren.group(2):
            return f"{base} ({inner})"

    if ". " in text:
        parts = text.split(". ")
        localized = [_localize(part) for part in parts]
        if localized != parts:
            return ". ".join(localized)

    return text


def localize_stored(message):
    """Turkce saklanan olay metnini secili dilde dondurur."""
    if not isinstance(message, str) or i18n.current_language() == "tr":
        return message
    try:
        return _localize(message)
    except Exception:
        return message
