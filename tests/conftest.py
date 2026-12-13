import pytest

from sentinelguard.core import i18n, protection_state, usb_shield


@pytest.fixture(autouse=True)
def isolate_protection_state(tmp_path, monkeypatch):
    monkeypatch.setattr(protection_state, "default_path", lambda: tmp_path / "protection_state.json")


@pytest.fixture(autouse=True)
def isolate_usb_shield(monkeypatch):
    from unittest.mock import MagicMock

    registry = MagicMock(KEY_READ=0x20019, KEY_SET_VALUE=2, KEY_WOW64_64KEY=256)
    registry.QueryValueEx.side_effect = FileNotFoundError()
    monkeypatch.setattr(usb_shield, "winreg", registry)
    monkeypatch.setattr(usb_shield, "_last_renew", None)
    return registry


@pytest.fixture(autouse=True)
def fixed_language():
    """Mevcut testler Turkce metin bekler; dili tr'ye sabitle."""
    i18n.set_language("tr")
    yield
    i18n.set_language(None)
