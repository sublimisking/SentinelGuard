import os

import pytest

from sentinelguard.core import usb_shield


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    monkeypatch.setattr(usb_shield, "_last_renew", None)


def test_renew_throttled(tmp_path):
    lease = tmp_path / "lease" / "heartbeat"
    lease.parent.mkdir()
    usb_shield.renew(100, lease)
    os.utime(lease, (1, 1))
    usb_shield.renew(104, lease)
    assert lease.stat().st_mtime == 1
    usb_shield.renew(105, lease)
    assert lease.stat().st_mtime > 1


def test_renew_noop_without_folder(tmp_path):
    lease = tmp_path / "lease" / "heartbeat"
    usb_shield.renew(1, lease)
    assert not lease.parent.exists()


def test_release_idempotent(tmp_path):
    lease = tmp_path / "lease" / "heartbeat"
    lease.parent.mkdir()
    usb_shield.renew(1, lease)
    usb_shield.release(lease)
    usb_shield.release(lease)
    usb_shield.release(tmp_path / "none" / "heartbeat")
    assert not lease.exists()


def test_oserror_swallowed_and_logged(tmp_path, monkeypatch):
    lease = tmp_path / "lease" / "heartbeat"
    lease.parent.mkdir()
    errors = []

    def boom(*a, **k):
        raise PermissionError("no")

    monkeypatch.setattr(type(lease), "touch", boom)
    usb_shield.renew(1, lease, errors.append)
    monkeypatch.setattr(type(lease), "unlink", boom)
    usb_shield.release(lease, errors.append)
    assert len(errors) == 2


def test_status(monkeypatch):
    from unittest.mock import MagicMock
    import sys

    registry = MagicMock()
    monkeypatch.setitem(sys.modules, "winreg", registry)
    registry.QueryValueEx.return_value = ("blocked", registry.REG_SZ)
    assert usb_shield.status() == "blocked"
    registry.OpenKey.assert_called_once_with(registry.HKEY_LOCAL_MACHINE, r"SOFTWARE\SentinelGuard\UsbShield")
    registry.QueryValueEx.assert_called_once_with(registry.OpenKey.return_value.__enter__.return_value, "State")
    registry.QueryValueEx.return_value = (1, registry.REG_DWORD)
    assert usb_shield.status() is None
    registry.QueryValueEx.side_effect = PermissionError()
    assert usb_shield.status() is None
    registry.OpenKey.side_effect = FileNotFoundError()
    assert usb_shield.status() is None


# --- app wiring ---
from unittest.mock import Mock, patch

from test_motion_integration import make_app


def test_arm_exception_releases_and_disarms(tmp_path):
    app = make_app(tmp_path)
    with patch.object(usb_shield, "release") as release:
        with patch.object(app, "_save_protection_state", side_effect=RuntimeError("x")):
            with pytest.raises(RuntimeError):
                app.activate_protection()
    release.assert_called()
    assert not app.security_manager.is_armed


def test_disarm_releases_before_siren_stop(tmp_path):
    app = make_app(tmp_path)
    app.security_manager.on_before_disarm = app._release_usb_shield
    app.alarm_manager.stop_alarm.side_effect = RuntimeError("siren")
    with patch.object(usb_shield, "release") as release:
        with pytest.raises(RuntimeError):
            app.security_manager.disarm()
    release.assert_called_once()


def test_close_releases(tmp_path):
    app = make_app(tmp_path)
    app.security_manager.disarm()
    app.pin_window = app.root = Mock()
    app.audio_window = app.pin_change_window = None
    with patch.object(usb_shield, "release") as release:
        app.close()
    release.assert_called()
