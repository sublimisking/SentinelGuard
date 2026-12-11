import json
from datetime import datetime

import pytest

from sentinelguard.core import protection_state


def test_missing(tmp_path):
    assert protection_state.read_state(tmp_path / "missing") is None


@pytest.mark.parametrize("armed", [True, False])
def test_round_trip(tmp_path, armed):
    path = tmp_path / "nested" / "state.json"
    protection_state.write_state(armed, path)
    assert protection_state.read_state(path) is armed
    datetime.fromisoformat(json.loads(path.read_text())["updated_at"])


@pytest.mark.parametrize("content", [b"{", b"[]", b'{"armed":0}', b'{"armed":false,"updated_at":"oops"}', b"\xff"])
def test_corrupt(tmp_path, content):
    path = tmp_path / "state.json"
    path.write_bytes(content)
    with pytest.raises(ValueError):
        protection_state.read_state(path)


def test_failed_replace_preserves_previous_record(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    protection_state.write_state(True, path)

    def fail(source, target):
        assert target == path
        assert path.parent == type(path)(source).parent
        assert protection_state.read_state(source) is False
        raise OSError()

    monkeypatch.setattr(protection_state.os, "replace", fail)
    with pytest.raises(OSError):
        protection_state.write_state(False, path)
    assert protection_state.read_state(path) is True
    assert list(tmp_path.iterdir()) == [path]
