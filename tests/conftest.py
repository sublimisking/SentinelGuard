import pytest

from sentinelguard.core import audio_restore, guard, i18n, protection_state, usb_shield
from sentinelguard.monitors import lid_monitor


@pytest.fixture(autouse=True)
def isolate_protection_state(tmp_path, monkeypatch):
    monkeypatch.setattr(protection_state, "default_path", lambda: tmp_path / "protection_state.json")
    monkeypatch.setattr(audio_restore, "default_path", lambda: tmp_path / "audio_restore.json")


@pytest.fixture(autouse=True)
def isolate_guard_and_power(monkeypatch):
    """Testler gercek surec acmasin, bilgisayarin uyku ayarina dokunmasin."""
    from unittest.mock import Mock

    monkeypatch.setattr(guard, "start", Mock())
    monkeypatch.setattr(guard, "alive", Mock(return_value=True))
    monkeypatch.setattr(lid_monitor, "WindowsPower", Mock())


@pytest.fixture(autouse=True)
def isolate_speaker(monkeypatch):
    """Testler gercek ses seviyesine dokunmasin."""
    from unittest.mock import Mock

    monkeypatch.setattr(audio_restore, "AudioUtilities", Mock())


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
