import pytest

from sentinelguard.core import i18n, protection_state, usb_shield


@pytest.fixture(autouse=True)
def isolate_protection_state(tmp_path, monkeypatch):
    monkeypatch.setattr(protection_state, "default_path", lambda: tmp_path / "protection_state.json")


@pytest.fixture(autouse=True)
def isolate_usb_shield(tmp_path, monkeypatch):
    monkeypatch.setattr(usb_shield, "LEASE", tmp_path / "usbshield" / "lease" / "heartbeat")


@pytest.fixture(autouse=True)
def fixed_language():
    """Mevcut testler Turkce metin bekler; dili tr'ye sabitle."""
    i18n.set_language("tr")
    yield
    i18n.set_language(None)
