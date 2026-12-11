import json
import threading
import wave
from types import SimpleNamespace

import pytest

from sentinelguard.core import alarm_sounds, settings_store
from sentinelguard.core.audio_manager import AudioManager
from sentinelguard.core.camera_capture import save_camera_enabled
from sentinelguard.core.motion_settings import save_motion_enabled


def _wav(path):
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 1, 8000, 0, "NONE", ""))
        file.writeframes(bytes(301))


def _audio(path):
    manager = AudioManager.__new__(AudioManager)
    manager.settings_path = path
    manager.previous_outputs = None
    manager.get_audio_outputs = lambda: [SimpleNamespace(id="dev1")]
    return manager


def _save_audio(path):
    _audio(path).save_speaker_selection("dev1")


def _save_sound(path):
    src = path.parent / "s.wav"
    _wav(src)
    alarm_sounds.set_sound(path, "usb", src)


WRITERS = {
    "camera": lambda p: save_camera_enabled(True, p),
    "motion": lambda p: save_motion_enabled(True, p),
    "audio": _save_audio,
    "alarm_sounds": _save_sound,
}


@pytest.mark.parametrize("name", list(WRITERS))
@pytest.mark.parametrize("bad", ["{bozuk", "[1, 2]"])
def test_corrupt_file_is_backed_up_by_every_writer(tmp_path, name, bad):
    path = tmp_path / "settings.json"
    path.write_text(bad)
    WRITERS[name](path)
    assert (tmp_path / "settings.json.bak").read_text() == bad
    assert isinstance(json.loads(path.read_text()), dict)


@pytest.mark.parametrize("name", list(WRITERS))
def test_other_keys_are_kept_by_every_writer(tmp_path, name):
    path = tmp_path / "settings.json"
    path.write_text('{"ui": {"x": 1}}')
    WRITERS[name](path)
    data = json.loads(path.read_text())
    assert data["ui"] == {"x": 1}
    assert len(data) == 2
    assert not (tmp_path / "settings.json.bak").exists()


def test_read_flags_corruption(tmp_path):
    path = tmp_path / "s.json"
    assert settings_store.read(path) == ({}, False)
    path.write_text("[]")
    assert settings_store.read(path) == ({}, True)
    path.write_text("{x")
    assert settings_store.read(path) == ({}, True)


def test_concurrent_updates_do_not_lose_keys(tmp_path):
    path = tmp_path / "settings.json"
    errors = []

    def worker(i):
        try:
            for j in range(10):
                settings_store.update(path, lambda s: s.__setitem__(f"k{i}_{j}", j))
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(json.loads(path.read_text())) == 80


def test_default_path_without_localappdata(monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert settings_store.default_settings_path().name == "settings.json"


def test_alarm_sound_rolled_back_when_settings_write_fails(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    old = tmp_path / "old.wav"
    _wav(old)
    alarm_sounds.set_sound(path, "usb", old)
    dest = tmp_path / "sounds" / "usb.wav"
    path.write_text('{"alarm_sounds": {}}')
    original = dest.read_bytes()
    new = tmp_path / "new.wav"
    with wave.open(str(new), "wb") as f:
        f.setparams((1, 1, 16000, 0, "NONE", ""))
        f.writeframes(bytes(301))

    def boom(*a, **k):
        raise OSError("disk")

    monkeypatch.setattr(settings_store, "update", boom)
    with pytest.raises(OSError):
        alarm_sounds.set_sound(path, "usb", new)
    assert dest.read_bytes() == original
    assert not list((tmp_path / "sounds").glob("*.undo"))

    dest.unlink()
    with pytest.raises(OSError):
        alarm_sounds.set_sound(path, "usb", new)
    assert not dest.exists()


def test_whats_new_uses_shared_store_and_keeps_keys(tmp_path):
    from sentinelguard.core.whats_new_state import save_last_seen_version

    path = tmp_path / "settings.json"
    path.write_text('{"camera": {"enabled": true}}')
    assert save_last_seen_version("1.0", path) is True
    data = json.loads(path.read_text())
    assert data["camera"] == {"enabled": True}
    assert data["ui"]["last_seen_version"] == "1.0"
