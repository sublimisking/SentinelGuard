"""Donanım ve Tk gerektirmeyen sensör oturumu testleri."""

from unittest.mock import Mock, patch

import pytest

from sentinelguard.monitors.power_monitor import PowerMonitor
from test_motion_integration import codes, make_app


@pytest.fixture
def app(tmp_path):
    app = make_app(tmp_path)
    app.set_arm_summary(True)
    app.power_monitor.enabled = True
    app.security_manager.arm.side_effect = lambda: setattr(app.security_manager, "is_armed", True)
    app.security_manager.disarm.side_effect = lambda: setattr(app.security_manager, "is_armed", False)
    app.security_manager.start_fault_alarm.side_effect = app._request_siren
    return app


@pytest.fixture
def dialog():
    with patch("sentinelguard.app.ArmSummaryWindow") as window:
        yield window


def test_usb_failure_is_isolated_and_private(app):
    app.activate_protection()
    app.usb_monitor.process_events.side_effect = RuntimeError("private-device-path")
    app.usb_monitor.stop_session.side_effect = RuntimeError("private-stop-error")
    for _ in range(2):
        app.next_power_check = 0
        app.tick()
    app.usb_monitor.process_events.assert_called_once()
    app.usb_monitor.stop_session.assert_called_once()
    assert app.sensor_health["usb"] == "failed"
    for check in (app.power_monitor.check_power, app.input_monitor.check_input,
                  app.motion_monitor.check_motion, app.security_manager.check_pin_timeout):
        assert check.call_count == 2
    failures = [event for event in app.get_recent_events() if event.code == "SENSOR_FAILED"]
    assert [(event.category, event.message) for event in failures] == [
        ("system", "USB izleme hata nedeniyle kapatıldı")
    ]
    app.alarm_manager.start_alarm.assert_not_called()


def test_last_enabled_sensor_failure_starts_alarm_once(app, dialog):
    app.power_monitor.enabled = False
    app.set_motion_settings(False, "medium")
    app.input_monitor.start_session.side_effect = RuntimeError()
    app.activate_protection()
    app.usb_monitor.process_events.side_effect = RuntimeError()
    app.tick()
    app.tick()
    assert codes(app).count("ALL_SENSORS_FAILED") == 1
    assert codes(app).count("ALARM_STARTED") == 1
    app.security_manager.start_fault_alarm.assert_called_once_with("ALL_SENSORS_FAILED")
    app.show_pin_window.assert_called_once()


def test_pin_timeout_exception_remains_fail_closed(app):
    app.activate_protection()
    app.security_manager.check_pin_timeout.side_effect = RuntimeError()
    app.tick()
    app.tick()
    assert app.monitor_fault
    assert codes(app).count("MONITOR_ERROR") == 1
    app.security_manager.start_fault_alarm.assert_called_once()
    app.show_pin_window.assert_called_once()


def test_start_failure_waits_for_summary_acknowledgement(app, dialog):
    app.usb_monitor.start_session.side_effect = RuntimeError()
    app.activate_protection()
    assert app.security_manager.is_armed
    assert app.sensor_health["usb"] == "failed"
    assert codes(app).count("ARMED") == 1
    dialog.assert_called_once()
    root, rows, done = dialog.call_args.args
    assert root is app.root
    assert "USB ✗ (hata)" in rows
    app.root.withdraw.assert_not_called()
    done(True)
    assert app.get_arm_summary() is False
    dialog.return_value.destroy.assert_called_once()
    app.root.withdraw.assert_called_once()


def test_no_sensor_aborts_arm(app, dialog):
    app.power_monitor.enabled = False
    app.set_motion_settings(False, "medium")
    app.usb_monitor.start_session.side_effect = RuntimeError()
    app.input_monitor.start_session.side_effect = RuntimeError()
    app.activate_protection()
    assert not app.security_manager.is_armed
    assert "ARM_FAILED" in codes(app)
    assert "ARMED" not in codes(app)
    app._unlock_pin_record.assert_called_once()
    dialog.assert_not_called()
    app.alarm_manager.start_alarm.assert_not_called()


@pytest.mark.parametrize(("reading", "state", "reason"), [
    (None, "off_no_battery", "batarya yok"),
    (False, "off_no_adapter", "adaptör takılı değil"),
])
def test_power_reason_uses_initial_reading(app, dialog, reading, state, reason):
    app.power_monitor = PowerMonitor(Mock())
    app.power_monitor.get_power_state = Mock(return_value=reading)
    app.activate_protection()
    app.tick()
    assert app.sensor_health["power"] == state
    app.power_monitor.get_power_state.assert_called_once()
    assert f"Güç ✗ ({reason})" in dialog.call_args.args[1]


@pytest.mark.parametrize("ready", [True, False])
def test_all_enabled_withdraws_immediately(app, dialog, ready):
    app.motion_monitor.is_ready = ready
    app.activate_protection()
    assert app.sensor_health["motion"] == ("active" if ready else "preparing")
    dialog.assert_not_called()
    app.root.withdraw.assert_called_once()


def test_suppressed_summary_still_visible_in_status_and_history(app, dialog):
    app.set_arm_summary(False)
    app.set_motion_settings(False, "medium")
    app.activate_protection()
    dialog.assert_not_called()
    app.root.withdraw.assert_called_once()
    summary = "Güç ✓ · USB ✓ · Giriş ✓ · Kamera ✗ (ayarlardan kapalı)"
    assert summary in app.status_var.set.call_args.args[0]
    assert summary in app.get_recent_events()[0].message


def test_camera_ready_status_changes_once(app):
    app.activate_protection()
    app.tick()
    assert app.sensor_health["motion"] == "preparing"
    app.motion_monitor.is_ready = True
    app.tick()
    assert app.sensor_health["motion"] == "active"
    app.status_var.set.assert_called_with("Koruma aktif. Kaldırma alarmı hazır.")
    app.status_var.set.reset_mock()
    app.tick()
    app.status_var.set.assert_not_called()


def test_session_failure_reported_on_disarm_and_retried_on_arm(app):
    app.activate_protection()
    app.usb_monitor.process_events.side_effect = RuntimeError()
    app.tick()
    app.on_disarmed()
    app.status_var.set.assert_called_with("Koruma kapatıldı. Oturumda kapanan sensör: USB")
    assert app.sensor_health == {}
    app.activate_protection()
    assert app.sensor_health["usb"] == "active"
    assert app.usb_monitor.start_session.call_count == 2


def test_motion_worker_error_uses_only_camera_event(app):
    app.activate_protection()
    app.motion_monitor.take_error.return_value = "camera-path"
    app.tick()
    app.tick()
    assert app.sensor_health["motion"] == "failed"
    assert codes(app).count("MOTION_UNAVAILABLE") == 1
    assert "SENSOR_FAILED" not in codes(app)
    app.motion_monitor.stop_session.assert_called_once()
    app.alarm_manager.start_alarm.assert_not_called()


def test_motion_readiness_requires_settled_reference_frame():
    import numpy as np
    from sentinelguard.monitors.motion_detector import MotionDetector
    from sentinelguard.monitors.motion_monitor import MotionMonitor

    detector = MotionDetector(settle_seconds=10)
    detector.reset(0)
    monitor = MotionMonitor(Mock())
    frame = np.zeros((120, 160, 3), dtype=np.uint8)
    frame[:, 80:] = 200
    monitor._process_frame(detector, frame, 9, monitor._stop_event)
    assert not monitor.is_ready
    monitor._process_frame(detector, np.zeros_like(frame), 10, monitor._stop_event)
    assert not monitor.is_ready
    monitor._process_frame(detector, frame, 11, monitor._stop_event)
    assert monitor.is_ready
    monitor.stop_session()
    assert not monitor.is_ready


def _open_summary(app, dialog):
    app.usb_monitor.start_session.side_effect = RuntimeError()
    app.activate_protection()
    dialog.assert_called_once()
    app.input_monitor.start_session.reset_mock()
    app.motion_monitor.start_session.reset_mock()
    app.input_monitor.check_input.reset_mock()
    app.motion_monitor.check_motion.reset_mock()
    return dialog.call_args.args[2]


def test_modal_open_skips_input_and_motion_polling(app, dialog):
    _open_summary(app, dialog)
    app.tick()
    app.input_monitor.check_input.assert_not_called()
    app.motion_monitor.check_motion.assert_not_called()
    app.power_monitor.check_power.assert_called()
    app.alarm_manager.start_alarm.assert_not_called()


@pytest.mark.parametrize("suppress", [False, True])
def test_modal_close_refreshes_baselines(app, dialog, suppress):
    done = _open_summary(app, dialog)
    done(suppress)  # Tamam ve X ayni callback'i kullanir
    app.input_monitor.start_session.assert_called_once_with()
    app.motion_monitor.reset_baseline.assert_called_once_with()
    app.motion_monitor.start_session.assert_not_called()
    assert app.sensor_health["motion"] == "preparing"
    app.tick()
    app.input_monitor.check_input.assert_called_once()
    app.motion_monitor.check_motion.assert_called_once()


def test_router_exception_starts_siren_and_keeps_sensor_active(app):
    from sentinelguard.app import AlarmDeliveryError, SecurityEventRouter
    router = SecurityEventRouter(Mock(handle_event=Mock(return_value=True)), Mock(),
                                 Mock(side_effect=RuntimeError("boom")))
    with pytest.raises(AlarmDeliveryError):
        router.handle_event("INPUT_DETECTED")
    app.activate_protection()
    app.input_monitor.check_input.side_effect = AlarmDeliveryError("boom")
    app.tick()
    app.tick()
    assert app.sensor_health["input"] == "active"
    assert "SENSOR_FAILED" not in codes(app)
    assert codes(app).count("MONITOR_ERROR") == 1
    assert codes(app).count("ALARM_STARTED") == 1
    app.security_manager.start_fault_alarm.assert_called_once()
    app.show_pin_window.assert_called_once()
    app.input_monitor.stop_session.assert_not_called()


def _frame_monitor():
    from sentinelguard.monitors import motion_monitor as mm
    monitor = mm.MotionMonitor(Mock())
    detector = Mock()
    detector.update.side_effect = RuntimeError("bad frame")
    return mm, monitor, detector


def test_single_bad_frame_keeps_motion_sensor_alive():
    mm, monitor, detector = _frame_monitor()
    monitor._process_frame(detector, None, 0, monitor._stop_event)
    assert monitor.take_error() is None


def test_consecutive_bad_frames_disable_and_success_resets():
    mm, monitor, detector = _frame_monitor()
    stop = monitor._stop_event
    n = mm.MAX_CONSECUTIVE_FRAME_ERRORS
    for _ in range(n - 1):
        monitor._process_frame(detector, None, 0, stop)
    detector.update.side_effect = None
    detector.update.return_value = False
    detector.obstructed = False
    monitor._process_frame(detector, None, 0, stop)  # basari sayaci sifirlar
    detector.update.side_effect = RuntimeError("bad frame")
    for _ in range(n - 1):
        monitor._process_frame(detector, None, 0, stop)
    assert monitor.take_error() is None
    monitor._process_frame(detector, None, 0, stop)
    assert monitor.take_error() == "bad frame"


@pytest.fixture
def tk_root():
    import customtkinter as ctk
    import tkinter
    try:
        root = ctk.CTk()
    except tkinter.TclError:
        pytest.skip("Tk yok")
    yield root
    root.destroy()


def _real_window(root, monkeypatch, timeout=15):
    from sentinelguard.ui import arm_summary_window as mod
    monkeypatch.setattr(mod, "SUMMARY_TIMEOUT_SECONDS", timeout)
    done = Mock()
    try:
        window = mod.ArmSummaryWindow(root, ["USB x"], done)
    except Exception as error:
        pytest.skip(f"Pencere kurulamadi: {error}")
    return window, done


def test_x_button_calls_on_done_like_ok(tk_root, monkeypatch):
    window, done = _real_window(tk_root, monkeypatch)
    window.tk.call(window.protocol("WM_DELETE_WINDOW"))
    window.tk.call(window.protocol("WM_DELETE_WINDOW"))
    done.assert_called_once_with(False)
    window.destroy()


def test_window_auto_closes_after_timeout(tk_root, monkeypatch):
    import time
    window, done = _real_window(tk_root, monkeypatch, timeout=0)
    end = time.time() + 2
    while not done.called and time.time() < end:
        tk_root.update()
    done.assert_called_once_with(False)
    window.destroy()


def test_app_deadline_restores_polling_and_refreshes(app, dialog):
    done = _open_summary(app, dialog)
    app.summary_deadline = 0
    app.tick()
    dialog.return_value.destroy.assert_called_once()
    assert app.summary_window is None
    app.input_monitor.start_session.assert_called_once_with()
    app.motion_monitor.reset_baseline.assert_called_once_with()
    app.motion_monitor.start_session.assert_not_called()
    app.tick()
    app.input_monitor.check_input.assert_called()
    app.motion_monitor.check_motion.assert_called()
    done(False)  # gec gelen UI callback'i ikinci kez calismaz
    app.input_monitor.start_session.assert_called_once_with()


def test_pin_window_exception_keeps_siren_and_record(app):
    app.activate_protection()
    app.show_pin_window.side_effect = RuntimeError("ui")
    app.input_monitor.check_input.side_effect = AlarmDeliveryError_()
    app.tick()
    codes_ = codes(app)
    assert "MONITOR_ERROR" in codes_ and "ALARM_STARTED" in codes_
    app.security_manager.start_fault_alarm.assert_called_once()
    app.motion_monitor.check_motion.assert_called_once()


def AlarmDeliveryError_():
    from sentinelguard.app import AlarmDeliveryError
    return AlarmDeliveryError("x")


def test_summary_constructor_failure_withdraws_root(app, dialog):
    dialog.side_effect = RuntimeError("tk")
    app.usb_monitor.start_session.side_effect = RuntimeError()
    app.activate_protection()
    assert app.security_manager.is_armed
    assert app.summary_window is None
    app.root.withdraw.assert_called_once()
    assert "SUMMARY_FAILED" in codes(app)


def test_unexpected_motion_exception_reports_camera_unavailable(app):
    app.activate_protection()
    app.motion_monitor.check_motion.side_effect = RuntimeError("x")
    app.tick()
    assert app.sensor_health["motion"] == "failed"
    assert "MOTION_UNAVAILABLE" in codes(app)
    assert "SENSOR_FAILED" not in codes(app)


def test_stale_thread_does_not_pollute_frame_counter():
    mm, monitor, detector = _frame_monitor()
    old_stop = __import__("threading").Event()
    old_stop.set()
    for _ in range(mm.MAX_CONSECUTIVE_FRAME_ERRORS + 2):
        monitor._process_frame(detector, None, 0, old_stop)
    assert monitor._frame_errors == 0
    assert monitor.take_error() is None


def test_reset_baseline_clears_flags_without_restart():
    from sentinelguard.monitors.motion_monitor import MotionMonitor
    monitor = MotionMonitor(Mock())
    monitor._motion_flag.set()
    monitor._ready = True
    monitor.reset_baseline()
    assert not monitor._motion_flag.is_set() and not monitor.is_ready
    assert monitor._thread is None


def test_reset_baseline_during_update_discards_stale_result():
    from sentinelguard.monitors.motion_monitor import MotionMonitor
    monitor = MotionMonitor(Mock())
    detector = Mock()
    detector.is_ready = True
    detector.obstructed = False
    detector.last_ratio = 0.5

    def update(frame, now):
        monitor.reset_baseline()  # ana thread update sirasinda sifirlar
        return True

    detector.update.side_effect = update
    monitor._process_frame(detector, None, 0, monitor._stop_event)
    assert not monitor._motion_flag.is_set()
    assert not monitor.is_ready


def test_disarm_survives_summary_destroy_error(app, dialog):
    _open_summary(app, dialog)
    dialog.return_value.destroy.side_effect = RuntimeError("tk")
    app.on_disarmed()
    assert app.summary_window is None
    assert "DISARMED" in codes(app)


def test_alarm_started_message_names_first_cause(app):
    app._record_alarm_start("INPUT_DETECTED", "PIN_TIMEOUT")
    started = [e for e in app.get_recent_events() if e.code == "ALARM_STARTED"]
    assert len(started) == 1
    assert "PIN süresi doldu" in started[0].message


def test_alarm_started_message_uses_first_cause_not_latest(app):
    app.security_manager.alarm_cause = "USB_CONNECTED"
    app._record_alarm_start("MOTION_DETECTED")
    started = [e for e in app.get_recent_events() if e.code == "ALARM_STARTED"]
    assert "USB cihazı bağlandı" in started[0].message


class FakeSiren:
    """start_alarm istenirse hata verir ya da ses thread'i hemen olur."""

    def __init__(self):
        self.alarm_active = False
        self.start_count = 0
        self.issues = []
        self.raise_on_start = False
        self.dies = True

    def start_alarm(self):
        self.start_count += 1
        self.issues.append(("ALARM_FAILED", "Ses calinamadi"))
        self.issues.append(("ALARM_DEGRADED", "Ses yolu"))
        if self.raise_on_start:
            raise RuntimeError("ses yok")
        self.alarm_active = not self.dies

    def stop_alarm(self):
        self.alarm_active = False

    def drain_issues(self):
        issues, self.issues = self.issues, []
        return issues


@pytest.fixture
def siren_app(app):
    from sentinelguard.app import SecurityEventRouter
    from sentinelguard.core.security_manager import SecurityManager
    now = [100.0]
    fake = FakeSiren()
    app.alarm_manager = fake
    app._retry_clock = lambda: now[0]
    app.motion_monitor.running = False
    app.security_manager = SecurityManager(
        fake, clock=lambda: now[0], alarm_starter=app._request_siren
    )
    app.security_manager.arm()
    router = SecurityEventRouter(
        app.security_manager, Mock(), on_security_event=app._on_security_event
    )
    return app, fake, now, router


def _run(app, now, seconds):
    for _ in range(int(seconds / 0.05)):
        now[0] += 0.05
        app.tick()


def test_dying_siren_is_rate_limited_and_failure_logged_once(siren_app):
    app, fake, now, router = siren_app
    fake.raise_on_start = True
    router.handle_event("USB_CONNECTED")
    _run(app, now, 10)
    assert fake.start_count - 1 <= 5
    codes_ = codes(app)
    assert codes_.count("ALARM_FAILED") == 1
    assert codes_.count("ALARM_DEGRADED") == 1
    assert "USB_CONNECTED" in codes_


def test_siren_exception_does_not_block_security_event_or_pin_timeout(siren_app):
    app, fake, now, router = siren_app
    fake.raise_on_start = True
    router.handle_event("USB_CONNECTED")
    assert "USB_CONNECTED" in codes(app)
    app.security_manager._alarm_cause = None  # PIN akisini ayri dene
    router.handle_event("INPUT_DETECTED")
    _run(app, now, 11)
    assert "PIN_TIMEOUT" in codes(app)


def test_input_takes_no_photo_but_pin_timeout_does(siren_app):
    app, fake, now, router = siren_app
    fake.dies = False
    router.handle_event("INPUT_DETECTED")
    app.camera_capture.capture_async.assert_not_called()
    _run(app, now, 11)
    assert "PIN_TIMEOUT" in codes(app)
    assert app.camera_capture.capture_async.call_count == 1


def test_events_during_siren_are_recorded_marked_and_throttled(siren_app):
    app, fake, now, router = siren_app
    fake.dies = False
    router.handle_event("POWER_DISCONNECTED")
    router.handle_event("INPUT_DETECTED")
    router.handle_event("INPUT_DETECTED")
    now[0] += 5.1
    router.handle_event("INPUT_DETECTED")
    messages = [e.message for e in app.get_recent_events() if e.code == "INPUT_DETECTED"]
    assert len(messages) == 2
    assert all(m.endswith("(alarm sırasında)") for m in messages)
    sm = app.security_manager
    assert sm.alarm_cause == "POWER_DISCONNECTED"
    assert sm.pin_deadline is None
    assert fake.start_count == 1
    assert app.camera_capture.capture_async.call_count == 1
    assert codes(app).count("ALARM_STARTED") == 1


def test_flag_reset_only_after_stable_recovery(siren_app):
    app, fake, now, router = siren_app
    fake.raise_on_start = True
    router.handle_event("USB_CONNECTED")
    _run(app, now, 1)
    assert "ALARM_FAILED" in app._logged_issue_codes
    fake.raise_on_start = False
    fake.dies = False
    _run(app, now, 1.5)   # kisa toparlanma
    assert "ALARM_FAILED" in app._logged_issue_codes
    _run(app, now, 3.0)   # kararli toparlanma
    assert app._logged_issue_codes == set()


def test_disarm_resets_alarm_failure_state(siren_app):
    app, fake, now, router = siren_app
    fake.raise_on_start = True
    router.handle_event("USB_CONNECTED")
    _run(app, now, 1)
    assert app._logged_issue_codes
    app.on_disarmed()
    assert app._logged_issue_codes == set()
    assert app._siren_retry_at == 0.0
    assert app._photo_started is False


def test_first_start_failure_captures_photo_then_single_alarm_started(siren_app):
    app, fake, now, router = siren_app
    fake.raise_on_start = True
    router.handle_event("USB_CONNECTED")
    assert app.camera_capture.capture_async.call_count == 1
    assert "ALARM_FAILED" in codes(app)
    assert "ALARM_STARTED" not in codes(app)
    fake.raise_on_start = False
    fake.dies = False
    _run(app, now, 5)
    started = [e for e in app.get_recent_events() if e.code == "ALARM_STARTED"]
    assert len(started) == 1
    assert "USB" in started[0].message
    assert app.camera_capture.capture_async.call_count == 1


def _chronological(app):
    return [e.code for e in reversed(app.event_store.recent(limit=50))]


def test_event_and_pin_timeout_are_recorded_before_siren_failure(siren_app):
    app, fake, now, router = siren_app
    fake.raise_on_start = True
    router.handle_event("USB_CONNECTED")
    order = _chronological(app)
    assert order.index("USB_CONNECTED") < order.index("ALARM_FAILED")
    app.security_manager._alarm_cause = None
    router.handle_event("INPUT_DETECTED")
    now[0] += 3.0
    _run(app, now, 11)
    order = _chronological(app)
    assert "PIN_TIMEOUT" in order


def test_instantly_dying_thread_still_logs_single_alarm_started(siren_app):
    app, fake, now, router = siren_app
    fake.dies = True
    router.handle_event("USB_CONNECTED")
    _run(app, now, 6)
    codes_ = codes(app)
    assert codes_.count("ALARM_STARTED") == 1
    order = _chronological(app)
    assert order.index("USB_CONNECTED") < order.index("ALARM_STARTED")


def test_sensor_fault_with_real_security_manager(siren_app):
    app, fake, now, router = siren_app
    fake.dies = False
    app.sensor_health = dict.fromkeys(("usb", "power", "input", "motion"), "failed")
    app.tick()
    order = _chronological(app)
    assert order.index("ALL_SENSORS_FAILED") < order.index("ALARM_STARTED")
    assert order.count("ALARM_STARTED") == 1
    assert app.security_manager.alarm_cause == "ALL_SENSORS_FAILED"
    assert app.camera_capture.capture_async.call_count == 1
