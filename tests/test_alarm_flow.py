from unittest.mock import Mock

import pytest

from sentinelguard.app import SecurityEventRouter
from sentinelguard.core.security_manager import SecurityManager
from sentinelguard.ui.pin_window import PinWindow
from test_motion_integration import make_app


@pytest.fixture
def session(tmp_path):
    app = make_app(tmp_path)
    now = [0.0]
    app.alarm_manager.alarm_active = False
    app.security_manager = SecurityManager(
        app.alarm_manager, lambda pin: pin == "123456", lambda: now[0],
        on_pin_check=app.check_pin_timeout,
    )
    app.security_manager.arm()
    app.event_router = SecurityEventRouter(
        app.security_manager, app.show_pin_window, app._on_security_event
    )
    app._start_photo_capture = Mock()
    return app, now


def history(app, code):
    return [e.message for e in app.event_store.recent() if e.code == code]


@pytest.mark.parametrize("event", ["USB_CONNECTED", "PIN_TIMEOUT"])
@pytest.mark.parametrize("fails", [True, False])
def test_trigger_already_persisted_at_start(session, event, fails):
    app, now = session
    seen = []

    def start():
        seen.append(history(app, event))
        if fails:
            raise OSError("speaker")

    app.alarm_manager.start_alarm.side_effect = start
    if event == "PIN_TIMEOUT":
        app.event_router.handle_event("INPUT_DETECTED")
        app._start_photo_capture.assert_not_called()
        now[0] = 10
        app.tick()
    else:
        app.event_router.handle_event(event)
    assert seen == [[app.EVENT_NAMES[event]]]
    assert len(history(app, "ALARM_FAILED")) == int(fails)
    assert len(history(app, "ALARM_STARTED")) == int(not fails)
    app._start_photo_capture.assert_called_once()


@pytest.mark.parametrize("path", ["tick", "window", "submit"])
def test_first_timeout_observer_and_next_session(session, path):
    app, now = session
    security = app.security_manager
    app.event_router.handle_event("INPUT_DETECTED")
    now[0] = 10
    if path == "tick":
        app.tick()
    elif path == "window":
        window = PinWindow.__new__(PinWindow)
        window.window = Mock()
        window.is_visible = True
        window.security_manager = security
        window.check_timeout = app.check_pin_timeout
        window.status_var = Mock()
        window.status_label = Mock()
        window._refresh()
    else:
        assert not security.submit_pin("000000")
    assert history(app, "PIN_TIMEOUT") == ["PIN süresi doldu"]
    assert security.pin_deadline is None
    app.tick()
    app.event_router.handle_event("MOTION_DETECTED")
    assert history(app, "MOTION_DETECTED")[0].endswith(" (alarm sirasinda)")
    assert security.submit_pin("123456")
    app.on_disarmed()
    app.activate_protection()
    now[0] += 20
    app.tick()
    assert security.is_armed and security.alarm_cause is None
    assert not security.pin_timeout_triggered
    assert len(history(app, "PIN_TIMEOUT")) == 1
    app.alarm_manager.start_alarm.assert_called_once()
    app._start_photo_capture.assert_called_once()


def test_followup_limits_each_code_independently(session):
    app, now = session
    app.event_router.handle_event("USB_CONNECTED")
    app.alarm_manager.alarm_active = True
    events = ["INPUT_DETECTED", "POWER_DISCONNECTED", "MOTION_DETECTED", "USB_DISCONNECTED"]
    for timestamp in (0, 4.99, 5):
        now[0] = timestamp
        for code in events:
            app.event_router.handle_event(code)
    app._handle_delivery_failure(RuntimeError())
    app.sensor_health = {}
    app.tick()
    for code in events:
        assert history(app, code) == [app.EVENT_NAMES[code] + " (alarm sirasinda)"] * 2
    for code in ("MONITOR_ERROR", "ALL_SENSORS_FAILED"):
        assert history(app, code) == [app.EVENT_NAMES[code] + " (alarm sirasinda)"]
    assert app.security_manager.alarm_cause == "USB_CONNECTED"
    assert app.security_manager.pin_deadline is None
    app._start_photo_capture.assert_called_once()
    app.alarm_manager.start_alarm.assert_called_once()


def test_instant_worker_exit_and_stable_recovery(session):
    app, now = session
    attempts = []
    issues = []

    def start():
        attempts.append(now[0])
        if len(attempts) == 1:
            raise OSError()
        issues.append(("ALARM_FAILED", "Ses hatası"))

    def drain():
        result = issues.copy()
        issues.clear()
        return result

    app.alarm_manager.drain_issues = drain
    app.alarm_manager.start_alarm.side_effect = start
    app.event_router.handle_event("USB_CONNECTED")
    for step in range(100):
        now[0] = step / 10
        app.tick()
    assert attempts == [0, 2, 4, 6, 8]
    assert history(app, "ALARM_STARTED") == ["Siren başlatıldı: USB cihazı bağlandı"]
    assert len(history(app, "ALARM_FAILED")) == 1

    app.alarm_manager.alarm_active = True
    now[0] = 10
    app.tick()
    now[0] = 11.99
    issues.append(("ALARM_FAILED", "Ses hatası"))
    app.tick()
    assert len(history(app, "ALARM_FAILED")) == 1
    now[0] = 12
    app.tick()
    app.alarm_manager.alarm_active = False
    issues.extend([("ALARM_FAILED", "Ses hatası")] * 2)
    app.tick()
    assert len(history(app, "ALARM_FAILED")) == 2
    app._start_photo_capture.assert_called_once()


def test_correct_pin_first_observes_expiration(session):
    app, now = session
    app.event_router.handle_event("INPUT_DETECTED")
    now[0] = 11
    assert app.security_manager.submit_pin("123456")
    assert not app.security_manager.is_armed
    assert app.security_manager.alarm_cause is None
    app.on_disarmed()
    app.activate_protection()
    app.tick()
    assert history(app, "PIN_TIMEOUT") == ["PIN süresi doldu"]
    app.alarm_manager.start_alarm.assert_called_once()
    app._start_photo_capture.assert_called_once()


def test_followup_and_retry_keep_first_sound(session):
    app, now = session
    settings = app._settings_path()
    settings.write_text('{"alarm_sounds":{"usb":"usb.wav","power":"power.wav"}}')
    (settings.parent / "sounds").mkdir(exist_ok=True)
    for name in ("usb.wav", "power.wav"):
        (settings.parent / "sounds" / name).write_bytes(b"RIFF")
    app.event_router.handle_event("USB_CONNECTED")
    selected = settings.parent / "sounds" / "usb.wav"
    app.alarm_manager.start_alarm.assert_called_once_with(selected)
    app.event_router.handle_event("POWER_DISCONNECTED")
    settings.write_text("{}")
    now[0] = 2
    app._check_siren()
    assert app.alarm_manager.start_alarm.call_count == 2
    app.alarm_manager.start_alarm.assert_called_with(selected)
