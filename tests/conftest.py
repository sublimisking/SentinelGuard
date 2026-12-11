import pytest

from sentinelguard.core import protection_state


@pytest.fixture(autouse=True)
def isolate_protection_state(tmp_path, monkeypatch):
    monkeypatch.setattr(protection_state, "default_path", lambda: tmp_path / "protection_state.json")
