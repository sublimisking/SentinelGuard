"""Kaldirma alarmi ayarlari: settings.json icindeki "motion" bolumu."""

from __future__ import annotations

from pathlib import Path

from sentinelguard.core.camera_capture import (
    _read_settings,
    default_settings_path,
    save_setting,
)

SENSITIVITY_THRESHOLDS = {"low": 0.60, "medium": 0.45, "high": 0.30}
DEFAULT_SENSITIVITY = "medium"


def _motion_section(settings_path: str | Path | None) -> dict:
    path = Path(settings_path) if settings_path else default_settings_path()
    motion = _read_settings(path).get("motion")
    return motion if isinstance(motion, dict) else {}


def load_motion_enabled(settings_path: str | Path | None = None) -> bool:
    enabled = _motion_section(settings_path).get("enabled")
    return enabled if isinstance(enabled, bool) else False


def save_motion_enabled(
    enabled: bool, settings_path: str | Path | None = None
) -> None:
    save_setting("motion", "enabled", bool(enabled), settings_path)


def load_motion_sensitivity(settings_path: str | Path | None = None) -> str:
    value = _motion_section(settings_path).get("sensitivity")
    if isinstance(value, str) and value in SENSITIVITY_THRESHOLDS:
        return value
    return DEFAULT_SENSITIVITY


def save_motion_sensitivity(
    value: str, settings_path: str | Path | None = None
) -> None:
    if value not in SENSITIVITY_THRESHOLDS:
        raise ValueError(f"Geçersiz hassasiyet: {value!r}")
    save_setting("motion", "sensitivity", value, settings_path)
