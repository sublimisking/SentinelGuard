import json
import os
import re
import subprocess
import time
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


def _age(path, seconds=sounds.ORPHAN_MIN_AGE_SECONDS + 60):
    old = time.time() - seconds
    os.utime(path, (old, old))


def _wavs(tmp_path):
    return sorted(p.name for p in (tmp_path / "sounds").glob("*.wav"))


def _new_wav(tmp_path, name, rate):
    path = tmp_path / name
    write_wav(path, rate)
    return path


def test_install_uses_unique_name_and_reset(tmp_path):
    settings = tmp_path / "settings.json"
    source = _new_wav(tmp_path, "özel.wav", 8000)
    raw = source.read_bytes()
    settings.write_text('{"camera":{"enabled":false},"alarm_sounds":{"pin":"pin-' + "a" * 32 + '.wav"}}')
    (tmp_path / "sounds").mkdir()
    (tmp_path / "sounds" / ("pin-" + "a" * 32 + ".wav")).write_bytes(raw)
    sounds.set_sound(settings, "usb", source)
    source.unlink()
    dest = sounds.selected_path(settings, "usb")
    assert re.fullmatch(r"usb-[0-9a-f]{32}\.wav", dest.name)
    assert dest.read_bytes() == raw
    assert json.loads(settings.read_text())["alarm_sounds"]["usb"] == dest.name
    sounds.set_sound(settings, "usb", None)
    assert dest.exists()  # hemen silinmez
    assert sounds.selected_path(settings, "usb") is None
    _age(dest)
    sounds.cleanup_orphans(settings)
    assert not dest.exists()
    assert json.loads(settings.read_text()) == {"camera": {"enabled": False}, "alarm_sounds": {"pin": "pin-" + "a" * 32 + ".wav"}}


def test_successful_replace_keeps_old_until_aged_cleanup(tmp_path):
    settings = tmp_path / "settings.json"
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "a.wav", 8000))
    old = sounds.selected_path(settings, "usb")
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "b.wav", 16000))
    new = sounds.selected_path(settings, "usb")
    assert new != old and old.exists() and new.exists()
    assert not list((tmp_path / "sounds").glob("*.part"))
    sounds.cleanup_orphans(settings)  # yeni sahipsiz: silinmez
    assert old.exists()
    _age(old)
    _age(new)
    sounds.cleanup_orphans(settings)
    assert _wavs(tmp_path) == [new.name]


def test_settings_failure_removes_only_new_file(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "a.wav", 8000))
    old = sounds.selected_path(settings, "usb")
    old_bytes, config = old.read_bytes(), settings.read_bytes()
    monkeypatch.setattr(sounds.settings_store, "update", Mock(side_effect=OSError("disk")))
    with pytest.raises(OSError):
        sounds.set_sound(settings, "usb", _new_wav(tmp_path, "b.wav", 16000))
    assert _wavs(tmp_path) == [old.name]
    assert old.read_bytes() == old_bytes and settings.read_bytes() == config


def test_orphan_delete_failure_is_swallowed_and_retried(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "a.wav", 8000))
    old = sounds.selected_path(settings, "usb")
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "b.wav", 16000))
    new = sounds.selected_path(settings, "usb")
    _age(old)
    monkeypatch.setattr(sounds.os, "unlink", Mock(side_effect=PermissionError("kilitli")))
    sounds.cleanup_orphans(settings)
    assert old.exists()
    monkeypatch.undo()
    sounds.cleanup_orphans(settings)
    assert _wavs(tmp_path) == [new.name]


def test_cleanup_skips_corrupt_settings_and_other_files(tmp_path):
    settings = tmp_path / "settings.json"
    folder = tmp_path / "sounds"
    folder.mkdir()
    orphan = folder / ("usb-" + "b" * 32 + ".wav")
    legacy = folder / "pin.wav"
    undo = folder / "usb.wav.undo"
    other = folder / "benim.wav"
    for path in (orphan, legacy, undo, other):
        path.write_bytes(b"x")
        _age(path)
    settings.write_text("bozuk{")
    sounds.cleanup_orphans(settings)
    assert orphan.exists()
    settings.write_text('{"alarm_sounds":{}}')
    sounds.cleanup_orphans(settings)
    assert not orphan.exists() and not legacy.exists()  # eski sabit ad da sahipsiz
    assert undo.exists() and other.exists()


def test_migrate_from_legacy_fixed_name(tmp_path):
    settings = tmp_path / "settings.json"
    folder = tmp_path / "sounds"
    folder.mkdir()
    legacy = folder / "usb.wav"
    write_wav(legacy, 8000)
    settings.write_text('{"alarm_sounds":{"usb":"usb.wav"}}')
    assert sounds.selected_path(settings, "usb") == legacy
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "b.wav", 16000))
    new = sounds.selected_path(settings, "usb")
    assert new.name != "usb.wav" and legacy.exists()
    _age(legacy)
    sounds.cleanup_orphans(settings)
    assert not legacy.exists() and new.exists()


def test_missing_selected_file_falls_back_to_default(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text('{"alarm_sounds":{"usb":"usb-' + "c" * 32 + '.wav"}}')
    assert sounds.selected_path(settings, "usb") is None


def test_copy_error_leaves_no_partial_and_keeps_old(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "a.wav", 8000))
    old = sounds.selected_path(settings, "usb")
    old_bytes = old.read_bytes()
    new = _new_wav(tmp_path, "b.wav", 16000)
    monkeypatch.setattr(sounds.os, "fdopen", Mock(side_effect=OSError("disk dolu")))
    with pytest.raises(OSError):
        sounds.set_sound(settings, "usb", new)
    monkeypatch.undo()
    assert sorted(p.name for p in (tmp_path / "sounds").iterdir()) == [old.name]
    assert old.read_bytes() == old_bytes and sounds.selected_path(settings, "usb") == old


def test_never_overwrites_existing_file(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    folder = tmp_path / "sounds"
    folder.mkdir()
    taken = folder / ("usb-" + "0" * 32 + ".wav")
    taken.write_bytes(b"mevcut")
    tokens = iter(["0" * 32, "1" * 32])
    monkeypatch.setattr(sounds.secrets, "token_hex", lambda n: next(tokens))
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "b.wav", 16000))
    assert taken.read_bytes() == b"mevcut"
    assert sounds.selected_path(settings, "usb").name == "usb-" + "1" * 32 + ".wav"


def test_young_orphan_not_deleted_old_orphan_deleted(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text('{"alarm_sounds":{}}')
    folder = tmp_path / "sounds"
    folder.mkdir()
    young = folder / ("usb-" + "1" * 32 + ".wav")
    old = folder / ("usb-" + "2" * 32 + ".wav")
    young.write_bytes(b"x")
    old.write_bytes(b"x")
    _age(old)
    sounds.cleanup_orphans(settings)
    assert young.exists() and not old.exists()


def test_cleanup_skips_junction_folder(tmp_path):
    if os.name != "nt":
        pytest.skip("junction yalniz Windows")
    target = tmp_path / "hedef"
    target.mkdir()
    victim = target / ("usb-" + "3" * 32 + ".wav")
    victim.write_bytes(b"x")
    _age(victim)
    settings = tmp_path / "ayar" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"alarm_sounds":{}}')
    link = settings.parent / "sounds"
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if result.returncode != 0:
        pytest.skip("junction olusturulamadi")
    sounds.cleanup_orphans(settings)
    assert victim.exists()


def test_cleanup_skips_junction_in_parent_chain(tmp_path):
    if os.name != "nt":
        pytest.skip("junction yalniz Windows")
    real = tmp_path / "gercek"
    (real / "sounds").mkdir(parents=True)
    victim = real / "sounds" / ("usb-" + "4" * 32 + ".wav")
    victim.write_bytes(b"x")
    _age(victim)
    (real / "settings.json").write_text('{"alarm_sounds":{}}')
    link = tmp_path / "baglanti"
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)], capture_output=True)
    if result.returncode != 0:
        pytest.skip("junction olusturulamadi")
    sounds.cleanup_orphans(link / "settings.json")
    assert victim.exists()


def test_startup_cleanup_exception_does_not_crash(monkeypatch, tmp_path):
    app = app_module.SentinelGuardApp.__new__(app_module.SentinelGuardApp)
    app.audio_manager = Mock(settings_path=tmp_path / "settings.json")
    monkeypatch.setattr(sounds, "cleanup_orphans", Mock(side_effect=RuntimeError("boom")))
    app._cleanup_orphan_sounds()


@pytest.mark.skipif(os.name != "nt", reason="Harf duyarsiz dosya sistemi (Windows)")
def test_cleanup_is_case_insensitive_for_referenced_name(tmp_path):
    settings = tmp_path / "settings.json"
    folder = tmp_path / "sounds"
    folder.mkdir()
    legacy = folder / "usb.wav"
    unique = folder / ("pin-" + "a" * 32 + ".wav")
    for path in (legacy, unique):
        path.write_bytes(b"x")
        _age(path)
    settings.write_text(json.dumps({"alarm_sounds": {"usb": "USB.wav", "pin": "PIN-" + "A" * 32 + ".WAV"}}))
    sounds.cleanup_orphans(settings)
    assert legacy.exists() and unique.exists()


def test_orphaned_file_age_counts_from_orphaning_time(tmp_path):
    settings = tmp_path / "settings.json"
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "a.wav", 8000))
    old = sounds.selected_path(settings, "usb")
    _age(old, 86400)
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "b.wav", 16000))
    assert time.time() - old.stat().st_mtime < 60
    sounds.cleanup_orphans(settings)
    assert old.exists()
    # varsayilana donus da ayni
    new = sounds.selected_path(settings, "usb")
    _age(new, 86400)
    sounds.set_sound(settings, "usb", None)
    assert time.time() - new.stat().st_mtime < 60
    sounds.cleanup_orphans(settings)
    assert new.exists()


def test_utime_failure_is_swallowed(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "a.wav", 8000))
    monkeypatch.setattr(sounds.os, "utime", Mock(side_effect=PermissionError("kilitli")))
    sounds.set_sound(settings, "usb", _new_wav(tmp_path, "b.wav", 16000))
    assert sounds.selected_path(settings, "usb") is not None
