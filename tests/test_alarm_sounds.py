import json
import wave
from unittest.mock import Mock

import pytest

from sentinelguard import app as app_module
from sentinelguard.core import alarm_sounds as sounds


def write_wav(path, rate=8000):
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 1, rate, 0, "NONE", ""))
        file.writeframes(bytes(301))


@pytest.mark.parametrize(("cause", "group"), [
    ("USB_CONNECTED", "usb"), ("USB_DISCONNECTED", "usb"),
    ("POWER_DISCONNECTED", "power"), ("MOTION_DETECTED", "motion"),
    ("CAMERA_OBSTRUCTED", "camera"), ("PIN_TIMEOUT", "pin"),
    ("ALL_SENSORS_FAILED", "sensor"), ("MONITOR_ERROR", "sensor"),
    ("INPUT_DETECTED", None), ("PERSON_DETECTED", None), (None, None),
])
def test_cause_mapping(cause, group):
    assert sounds.CAUSE_GROUP.get(cause) == group


def test_install_and_reset(tmp_path):
    settings = tmp_path / "settings.json"
    source = tmp_path / "özel.wav"
    write_wav(source)
    raw = source.read_bytes()
    settings.write_text('{"camera":{"enabled":false},"alarm_sounds":{"pin":"pin.wav"}}')
    sounds.set_sound(settings, "usb", source)
    source.unlink()
    dest = sounds.selected_path(settings, "usb")
    assert dest == tmp_path / "sounds" / "usb.wav"
    assert dest.read_bytes() == raw
    assert json.loads(settings.read_text())["alarm_sounds"]["usb"] == dest.name
    sounds.set_sound(settings, "usb", None)
    assert not dest.exists()
    assert json.loads(settings.read_text()) == {"camera": {"enabled": False}, "alarm_sounds": {"pin": "pin.wav"}}


@pytest.mark.parametrize("data", ["bad", "[]", '{"alarm_sounds":1}', '{"alarm_sounds":{"usb":"../bad.wav"}}'])
def test_invalid_settings(tmp_path, data):
    settings = tmp_path / "settings.json"
    settings.write_text(data)
    assert sounds.selected_path(settings, "usb") is None


@pytest.mark.parametrize("bad", ["text", "compressed", "big", "missing", "long", "truncated"])
def test_invalid_import_preserves_selection(tmp_path, bad):
    settings = tmp_path / "settings.json"
    source = tmp_path / "source.wav"
    write_wav(source)
    original = source.read_bytes()
    sounds.set_sound(settings, "usb", source)
    config = settings.read_bytes()
    if bad == "compressed":
        source.write_bytes(original[:20] + bytes([6, 0]) + original[22:])
    elif bad == "text":
        source.write_text("invalid")
    elif bad == "big":
        source.write_bytes(bytes(sounds.MAX_BYTES + 1))
    elif bad == "missing":
        source.unlink()
    elif bad == "long":
        write_wav(source, 1)
    else:
        source.write_bytes(original[:-1])
    with pytest.raises((OSError, ValueError)):
        sounds.set_sound(settings, "usb", source)
    assert settings.read_bytes() == config
    assert sounds.selected_path(settings, "usb").read_bytes() == original

@pytest.mark.parametrize("armed,active", [(True, False), (False, True), (False, False)])
def test_preview_is_one_shot_toggle_only_while_idle(tmp_path, monkeypatch, armed, active):
    app = app_module.SentinelGuardApp.__new__(app_module.SentinelGuardApp)
    app.security_manager = Mock(is_armed=armed)
    app.alarm_manager = Mock(alarm_active=active)
    app._preview = None
    path = tmp_path / "usb.wav"
    write_wav(path, rate=8)
    app.get_sound = Mock(return_value=path)
    play = Mock()
    monkeypatch.setattr(app_module.winsound, "PlaySound", play)
    app.preview_sound("usb")
    if armed or active:
        play.assert_not_called()
    else:
        flags = app_module.winsound
        play.assert_called_once_with(str(path), flags.SND_ASYNC | flags.SND_FILENAME | flags.SND_NODEFAULT)
        app.preview_sound("usb")
        play.assert_called_with(None, 0)


def test_preview_stop_ignores_runtime_error(monkeypatch):
    app = app_module.SentinelGuardApp.__new__(app_module.SentinelGuardApp)
    app.security_manager = Mock(is_armed=False)
    app.alarm_manager = Mock(alarm_active=False)
    app._preview = ("usb", float("inf"))
    play = Mock(side_effect=RuntimeError)
    monkeypatch.setattr(app_module.winsound, "PlaySound", play)

    app.preview_sound("usb")

    play.assert_called_once_with(None, 0)
    assert app._preview is None


def _setup_existing(tmp_path):
    # Ayarda kayitli olmayan ama diskte duran eski WAV (yedekleme yolu)
    settings = tmp_path / "settings.json"
    new = tmp_path / "new.wav"
    write_wav(new, 16000)
    dest = tmp_path / "sounds" / "usb.wav"
    dest.parent.mkdir()
    write_wav(dest, 8000)
    return settings, new, dest, dest.read_bytes()


def test_undo_removed_after_success(tmp_path):
    settings, new, dest, _ = _setup_existing(tmp_path)
    sounds.set_sound(settings, "usb", new)
    assert dest.read_bytes() == new.read_bytes()
    assert not dest.with_name("usb.wav.undo").exists()


def test_settings_failure_restores_and_removes_undo(tmp_path, monkeypatch):
    settings, new, dest, original = _setup_existing(tmp_path)
    monkeypatch.setattr(sounds.settings_store, "update", Mock(side_effect=OSError("disk")))
    with pytest.raises(OSError):
        sounds.set_sound(settings, "usb", new)
    assert dest.read_bytes() == original
    assert not dest.with_name("usb.wav.undo").exists()


def test_restore_failure_keeps_undo_and_raises(tmp_path, monkeypatch):
    from pathlib import Path
    settings, new, dest, original = _setup_existing(tmp_path)
    undo = dest.with_name("usb.wav.undo")
    monkeypatch.setattr(sounds.settings_store, "update", Mock(side_effect=OSError("disk")))
    real_replace = Path.replace

    def replace(self, target):
        if self.name.endswith(".undo"):
            raise PermissionError("kilitli")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    with pytest.raises(PermissionError):
        sounds.set_sound(settings, "usb", new)
    assert undo.read_bytes() == original


def test_early_backup_failure_cleans_partial_undo(tmp_path, monkeypatch):
    settings, new, dest, original = _setup_existing(tmp_path)

    def copy(src, dst, *args, **kwargs):
        open(dst, "wb").write(b"partial")
        raise OSError("disk dolu")

    monkeypatch.setattr(sounds.shutil, "copy2", copy)
    with pytest.raises(OSError):
        sounds.set_sound(settings, "usb", new)
    assert dest.read_bytes() == original
    assert not dest.with_name("usb.wav.undo").exists()


def test_early_placement_failure_cleans_undo(tmp_path, monkeypatch):
    from pathlib import Path
    settings, new, dest, original = _setup_existing(tmp_path)
    real_replace = Path.replace

    def replace(self, target):
        if Path(target) == dest:
            raise PermissionError("kilitli")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    with pytest.raises(PermissionError):
        sounds.set_sound(settings, "usb", new)
    assert dest.read_bytes() == original
    assert not dest.with_name("usb.wav.undo").exists()


def _fail_restore(monkeypatch):
    from pathlib import Path
    real_replace = Path.replace

    def replace(self, target):
        if self.name.endswith(".undo"):
            raise PermissionError("kilitli")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    return real_replace


def test_two_failed_attempts_keep_original_undo(tmp_path, monkeypatch):
    settings, new, dest, original = _setup_existing(tmp_path)
    undo = dest.with_name("usb.wav.undo")
    monkeypatch.setattr(sounds.settings_store, "update", Mock(side_effect=OSError("disk")))
    _fail_restore(monkeypatch)
    for _ in range(2):
        with pytest.raises(OSError):
            sounds.set_sound(settings, "usb", new)
        assert undo.read_bytes() == original


def test_stale_undo_restored_before_new_attempt(tmp_path):
    settings, new, dest, original = _setup_existing(tmp_path)
    undo = dest.with_name("usb.wav.undo")
    undo.write_bytes(original)
    dest.write_bytes(b"yarim yeni")
    sounds.set_sound(settings, "usb", new)
    assert dest.read_bytes() == new.read_bytes()
    assert not undo.exists()


def test_stale_undo_restore_failure_rejects_and_keeps(tmp_path, monkeypatch):
    settings, new, dest, original = _setup_existing(tmp_path)
    undo = dest.with_name("usb.wav.undo")
    undo.write_bytes(original)
    dest.write_bytes(b"yarim yeni")
    _fail_restore(monkeypatch)
    with pytest.raises(OSError):
        sounds.set_sound(settings, "usb", new)
    assert undo.read_bytes() == original
    assert dest.read_bytes() == b"yarim yeni"
    assert not settings.exists()
