from unittest.mock import Mock

import pytest

from sentinelguard.app import SLEEP_GAP_SECONDS, SentinelGuardApp
from sentinelguard.core.security_manager import SecurityManager
from sentinelguard.monitors import lid_monitor
from sentinelguard.monitors.lid_monitor import LidMonitor


class FakePower:
    def __init__(self, first=True):
        self.first, self.awake, self.on_lid, self.token = first, None, None, None

    def keep_awake(self, enabled):
        self.awake = enabled

    def subscribe(self, on_lid):
        self.on_lid, self.token = on_lid, object()
        on_lid(self.first)  # Windows ilk durumu hemen bildirir
        return self.token

    def unsubscribe(self, token):
        assert token is self.token
        self.token = None


def monitor(first=True):
    power, router = FakePower(first), Mock()
    lid = LidMonitor(router, power)
    lid.start_session()
    lid.check_lid()
    return lid, power, router


def test_closing_the_lid_is_reported_once():
    lid, power, router = monitor()
    router.handle_event.assert_not_called()

    power.on_lid(False)
    lid.check_lid()
    lid.check_lid()

    router.handle_event.assert_called_once_with("LID_CLOSED")


def test_laptop_used_with_a_closed_lid_can_be_armed():
    lid, power, router = monitor(first=False)
    power.on_lid(True)
    lid.check_lid()
    router.handle_event.assert_not_called()

    power.on_lid(False)
    lid.check_lid()
    router.handle_event.assert_called_once_with("LID_CLOSED")


def test_idle_sleep_is_blocked_only_while_protected():
    lid, power, _ = monitor()
    assert power.awake is True

    lid.stop_session()

    assert power.awake is False
    assert power.token is None


def test_stop_before_start_and_twice_is_safe():
    LidMonitor(Mock()).stop_session()
    lid, _, _ = monitor()
    lid.stop_session()
    lid.stop_session()


def test_events_of_an_old_session_are_dropped():
    lid, power, router = monitor()
    old = power.on_lid
    lid.start_session()
    old(False)
    lid.check_lid()

    router.handle_event.assert_not_called()


# --- Uygulama tarafi ---

@pytest.fixture
def app(monkeypatch):
    app = SentinelGuardApp.__new__(SentinelGuardApp)
    app.security_manager = SecurityManager(Mock(), clock=lambda: app.now)
    app.event_router = Mock(handle_event=app.security_manager.handle_event)
    app._log_event = Mock()
    app.now = 50.0
    monkeypatch.setattr("sentinelguard.app.time.monotonic", lambda: app.now)
    app.security_manager.arm()
    return app


def test_lid_closing_starts_the_siren_at_once(app):
    app.security_manager.handle_event("LID_CLOSED")
    assert app.security_manager.alarm_cause == "LID_CLOSED"


def test_waking_up_asks_for_the_pin_before_the_siren(app):
    app._check_sleep()
    app.now += SLEEP_GAP_SECONDS + 1
    app._check_sleep()

    assert app._log_event.call_args.args[0] == "SYSTEM_RESUMED"
    assert app.security_manager.alarm_cause is None
    assert app.security_manager.pin_deadline == app.now + 10


def test_normal_ticks_are_not_sleep(app):
    for _ in range(100):
        app.now += 0.05
        app._check_sleep()
    app._log_event.assert_not_called()


def test_lid_monitor_failure_is_recorded_and_does_not_stop_arming(app):
    app.lid_monitor = Mock(start_session=Mock(side_effect=OSError("yok")))
    app._start_lid_monitor()

    assert app._log_event.call_args.args[0] == "LID_UNAVAILABLE"


def test_windows_calls_are_faked_in_tests():
    assert isinstance(lid_monitor.WindowsPower, Mock)
