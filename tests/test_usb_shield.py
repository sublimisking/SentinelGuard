import pytest

from sentinelguard.core import usb_shield


def test_renew_throttled(isolate_usb_shield, monkeypatch):
    reg = isolate_usb_shield
    monkeypatch.setattr(usb_shield.time, "time_ns", lambda: 123400)
    usb_shield.renew(100)
    usb_shield.renew(104)
    reg.OpenKey.assert_called_once_with(reg.HKEY_LOCAL_MACHINE, r"SOFTWARE\SentinelGuard\UsbShieldLease", 0, 0x102)
    reg.SetValueEx.assert_called_once_with(
        reg.OpenKey.return_value.__enter__.return_value, "Heartbeat", 0, reg.REG_QWORD, 116444736000001234
    )
    usb_shield.renew(105)
    assert reg.SetValueEx.call_count == 2


def test_release(isolate_usb_shield):
    reg = isolate_usb_shield
    usb_shield.release()
    reg.OpenKey.assert_called_once_with(reg.HKEY_LOCAL_MACHINE, usb_shield.LEASE, 0, 0x102)
    reg.DeleteValue.assert_called_once_with(reg.OpenKey.return_value.__enter__.return_value, "Heartbeat")
    reg.DeleteValue.side_effect = FileNotFoundError()
    usb_shield.release(on_error=pytest.fail)


@pytest.mark.parametrize("operation", [usb_shield.renew, usb_shield.release])
def test_missing_key(isolate_usb_shield, operation):
    isolate_usb_shield.OpenKey.side_effect = FileNotFoundError()
    operation(on_error=pytest.fail)
    isolate_usb_shield.SetValueEx.assert_not_called()
    isolate_usb_shield.DeleteValue.assert_not_called()


@pytest.mark.parametrize("operation", [usb_shield.renew, usb_shield.release, usb_shield.status])
def test_oserror(isolate_usb_shield, operation):
    errors = []
    error = PermissionError()
    isolate_usb_shield.OpenKey.side_effect = error
    operation(on_error=errors.append)
    assert errors == [error]


def test_status(isolate_usb_shield):
    reg = isolate_usb_shield
    reg.QueryValueEx.side_effect = None
    reg.QueryValueEx.return_value = ("blocked", reg.REG_SZ)
    assert usb_shield.status() == "blocked"
    reg.OpenKey.assert_called_once_with(reg.HKEY_LOCAL_MACHINE, r"SOFTWARE\SentinelGuard\UsbShield", 0, 0x20119)
    reg.QueryValueEx.assert_called_once_with(reg.OpenKey.return_value.__enter__.return_value, "State")
    reg.QueryValueEx.return_value = (1, reg.REG_DWORD)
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


def test_toggle_off_releases_and_persists(tmp_path):
    app = make_app(tmp_path)
    assert app.get_usb_shield() is True
    with patch.object(usb_shield, "release") as release:
        app.set_usb_shield(False)
    release.assert_called_once()
    assert app.get_usb_shield() is False
    with patch.object(usb_shield, "release") as release:
        app.set_usb_shield(True)
    release.assert_not_called()


@pytest.mark.parametrize("enabled, calls", [(True, 1), (False, 0)])
def test_tick_renews_only_when_enabled(tmp_path, enabled, calls):
    app = make_app(tmp_path)
    app.set_usb_shield(enabled)
    with patch.object(usb_shield, "renew") as renew:
        try:
            app.tick()
        except Exception:
            pass  # tick'in geri kalani bu testin konusu degil
    assert renew.call_count == calls


def test_install_update_busy_skips_dialog_and_log(tmp_path):
    app = make_app(tmp_path)
    app.security_manager.disarm()
    app.closed = False
    app.update_controller = Mock(busy=True)
    app._log_event = Mock()
    with patch("sentinelguard.app.messagebox.askyesno") as ask:
        app.install_update()
    ask.assert_not_called()
    app._log_event.assert_not_called()
    app.update_controller.install.assert_not_called()
