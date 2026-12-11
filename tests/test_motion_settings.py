import json

import pytest

from sentinelguard.core.camera_capture import save_camera_enabled
from sentinelguard.core.motion_settings import (
    SENSITIVITY_THRESHOLDS,
    load_motion_enabled,
    load_motion_sensitivity,
    save_motion_enabled,
    save_motion_sensitivity,
)


def test_defaults_when_file_missing(tmp_path):
    path = tmp_path / "settings.json"
    assert load_motion_enabled(path) is False
    assert load_motion_sensitivity(path) == "medium"


def test_thresholds():
    assert SENSITIVITY_THRESHOLDS == {"low": 0.60, "medium": 0.45, "high": 0.30}


def test_roundtrip_enabled_and_sensitivity(tmp_path):
    path = tmp_path / "settings.json"
    save_motion_enabled(False, path)
    save_motion_sensitivity("high", path)
    assert load_motion_enabled(path) is False
    assert load_motion_sensitivity(path) == "high"


def test_unknown_sensitivity_in_file_falls_back_to_medium(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"motion": {"sensitivity": "extreme"}}))
    assert load_motion_sensitivity(path) == "medium"


def test_corrupt_json_falls_back_to_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    assert load_motion_enabled(path) is False
    assert load_motion_sensitivity(path) == "medium"


def test_saving_motion_keeps_camera_setting(tmp_path):
    path = tmp_path / "settings.json"
    save_camera_enabled(False, path)
    save_motion_enabled(True, path)
    save_motion_sensitivity("low", path)
    data = json.loads(path.read_text())
    assert data["camera"]["enabled"] is False
    assert data["motion"] == {"enabled": True, "sensitivity": "low"}


def test_save_invalid_sensitivity_raises(tmp_path):
    with pytest.raises(ValueError):
        save_motion_sensitivity("extreme", tmp_path / "settings.json")
