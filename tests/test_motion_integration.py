"""Kaldirma alarminin uygulama oturumuna baglanmasi testleri."""

import queue
from types import SimpleNamespace
from unittest.mock import Mock

from sentinelguard.core import protection_state
from sentinelguard.core.security_manager import SecurityManager
from sentinelguard.app import SentinelGuardApp
from sentinelguard.core.camera_capture import save_camera_enabled
from sentinelguard.core.event_store import EventStore
from sentinelguard.core.motion_settings import (
    load_motion_enabled,
    load_motion_sensitivity,
    save_motion_enabled,
    save_motion_sensitivity,
)
from sentinelguard.monitors.motion_monitor import MotionMonitor


def make_app(tmp_path, motion_enabled=True, sensitivity="medium"):
    app = SentinelGuardApp.__new__(SentinelGuardApp)
    app.event_store = EventStore(tmp_path / "events.db")
    app.audio_manager = SimpleNamespace(settings_path=tmp_path / "settings.json")
    app._reset_alarm_session()
    app._photo_results = queue.Queue()
    app.sensor_health = dict.fromkeys(("usb", "power", "input", "motion"), "active")
    app._all_failed_logged = False
    app.closed = False
    app.monitor_fault = False
    app.next_power_check = 0.0
    app.arming_after_id = None
    app.alarm_manager = SimpleNamespace(alarm_active=True, start_alarm=Mock(), stop_alarm=Mock())
    app.security_manager = SecurityManager(app.alarm_manager)
    app.security_manager.arm()
    app.security_manager.check_pin_timeout = Mock(wraps=app.security_manager.check_pin_timeout)
    app.pin_manager = Mock()
    app._lock_pin_record = Mock()
    app._unlock_pin_record = Mock()
    app.power_monitor = Mock()
    app.usb_monitor = Mock()
    app.input_monitor = Mock()
    app.motion_monitor = Mock()
    app.motion_monitor.is_ready = False
    app.motion_monitor.take_error.return_value = None
    app.camera_capture = Mock()
    app.root = Mock()
    app.status_var = Mock()
    app.arm_button = Mock()
    app.show_pin_window = Mock()
    app.set_arm_summary(False)
    save_camera_enabled(True, app.audio_manager.settings_path)
    save_motion_enabled(motion_enabled, app.audio_manager.settings_path)
    save_motion_sensitivity(sensitivity, app.audio_manager.settings_path)
    return app


def codes(app):
    return [record.code for record in app.event_store.recent(limit=50)]


def test_activate_protection_starts_motion_monitor_when_enabled(tmp_path):
    app = make_app(tmp_path, True, "high")
    app.activate_protection()
    app.motion_monitor.start_session.assert_called_once_with("high")
    assert "ARMED" in codes(app)


def test_motion_not_started_when_setting_disabled(tmp_path):
    app = make_app(tmp_path, False)
    app.activate_protection()
    app.motion_monitor.start_session.assert_not_called()
    assert "ARMED" in codes(app)


SUMMARY_PREFIX = "Koruma aktif. Güç ✓ · USB ✓ · Giriş ✓ · Kamera "


def test_armed_status_mentions_camera_when_motion_enabled(tmp_path):
    app = make_app(tmp_path, True)
    app.activate_protection()
    app.status_var.set.assert_called_with(SUMMARY_PREFIX + "⏳ (hazırlanıyor)")


def test_armed_status_reports_disabled_motion(tmp_path):
    app = make_app(tmp_path, False)
    app.activate_protection()
    app.status_var.set.assert_called_with(SUMMARY_PREFIX + "✗ (ayarlardan kapalı)")


def test_armed_status_reports_motion_start_failure(tmp_path):
    app = make_app(tmp_path, True)
    app.motion_monitor.start_session.side_effect = RuntimeError("kamera yok")
    app.activate_protection()
    app.status_var.set.assert_called_with(SUMMARY_PREFIX + "✗ (hata)")


def test_stop_monitors_stops_motion_monitor(tmp_path):
    app = make_app(tmp_path)
    app.stop_monitors()
    app.motion_monitor.stop_session.assert_called_once_with()


def test_tick_calls_check_motion_when_armed(tmp_path):
    app = make_app(tmp_path)
    app.tick()
    app.motion_monitor.check_motion.assert_called_once_with()


def test_tick_does_not_check_motion_when_disarmed(tmp_path):
    app = make_app(tmp_path)
    app.security_manager.is_armed = False
    app.tick()
    app.motion_monitor.check_motion.assert_not_called()


def test_tick_ignores_motion_while_pin_window_open(tmp_path):
    app = make_app(tmp_path)
    app.security_manager.handle_event("INPUT_DETECTED")
    app.motion_monitor.take_error.return_value = "Kamera açılamadı"
    app.tick()
    app.motion_monitor.check_motion.assert_not_called()
    # Kamera hatasi yine de kaydedilir
    assert codes(app).count("MOTION_UNAVAILABLE") == 1


def test_motion_pending_during_pin_window_fires_after_window_clears(tmp_path):
    app = make_app(tmp_path)
    router = Mock()
    monitor = MotionMonitor(router)
    monitor._motion_flag.set()  # thread hareketi PIN suresi icinde gordu
    app.motion_monitor = monitor
    app.security_manager.handle_event("INPUT_DETECTED")
    app.tick()
    app.tick()
    router.handle_event.assert_not_called()
    # PIN penceresi kapandi (koruma hala acik): bekleyen hareket kaybolmaz
    app.security_manager.pin_deadline = None
    app.tick()
    app.tick()
    router.handle_event.assert_called_once_with("MOTION_DETECTED")


def test_motion_error_logged_once_as_motion_unavailable_and_protection_continues(
    tmp_path,
):
    app = make_app(tmp_path)
    app.motion_monitor.take_error.return_value = "Kamera açılamadı"
    app.tick()
    app.tick()
    assert codes(app).count("MOTION_UNAVAILABLE") == 1
    assert app.monitor_fault is False
    app.alarm_manager.start_alarm.assert_not_called()
    app.input_monitor.check_input.assert_called()


def test_motion_monitor_failure_in_start_does_not_abort_arming(tmp_path):
    app = make_app(tmp_path)
    app.motion_monitor.start_session.side_effect = RuntimeError("kamera yok")
    app.activate_protection()
    logged = codes(app)
    assert "ARM_FAILED" not in logged
    assert logged.count("MOTION_UNAVAILABLE") == 1
    assert "ARMED" in logged
    app.root.withdraw.assert_called_once_with()
    # Ayni oturumda tick tekrar kayit yazmamali.
    app.tick()
    assert codes(app).count("MOTION_UNAVAILABLE") == 1


def test_alarm_photo_uses_motion_latest_frame_when_available(tmp_path):
    app = make_app(tmp_path)
    frame = object()
    app.motion_monitor.running = True
    app.motion_monitor.latest_frame.return_value = frame
    app._on_security_event(app.security_manager.handle_event("USB_CONNECTED"))
    args, kwargs = app.camera_capture.capture_async.call_args
    assert kwargs.get("frame") is frame


def test_alarm_photo_skips_second_camera_open_while_monitor_has_no_frame(tmp_path):
    app = make_app(tmp_path)
    app.motion_monitor.running = True
    app.motion_monitor.latest_frame.return_value = None
    app._on_security_event(app.security_manager.handle_event("USB_CONNECTED"))
    # Izleyici kamerayi tutuyor: kamerayi ikinci kez acmaya calisma
    app.camera_capture.capture_async.assert_not_called()
    app._drain_photo_results()
    assert "PHOTO_FAILED" in codes(app)


def test_alarm_photo_falls_back_to_normal_capture_when_monitor_not_running(
    tmp_path,
):
    app = make_app(tmp_path)
    app.motion_monitor.running = False
    app.motion_monitor.latest_frame.return_value = None
    app._on_security_event(app.security_manager.handle_event("USB_CONNECTED"))
    args, kwargs = app.camera_capture.capture_async.call_args
    assert kwargs.get("frame") is None


def test_alarm_photo_respects_camera_disabled_with_frame(tmp_path):
    app = make_app(tmp_path)
    save_camera_enabled(False, app.audio_manager.settings_path)
    app.motion_monitor.running = True
    app.motion_monitor.latest_frame.return_value = object()
    app._on_security_event(app.security_manager.handle_event("USB_CONNECTED"))
    app.camera_capture.capture_async.assert_not_called()


def test_app_tolerates_missing_motion_monitor(tmp_path):
    app = make_app(tmp_path)
    app.motion_monitor = None
    app.activate_protection()
    app.tick()
    app.stop_monitors()
    app._on_security_event(app.security_manager.handle_event("USB_CONNECTED"))
    assert "ARMED" in codes(app)


def test_motion_settings_roundtrip(tmp_path):
    app = make_app(tmp_path, False, "low")
    assert app.get_motion_settings() == (False, "low")
    app.set_motion_settings(True, "high")
    path = app.audio_manager.settings_path
    assert load_motion_enabled(path) is True
    assert load_motion_sensitivity(path) == "high"
    assert app.get_motion_settings() == (True, "high")


def test_restore_uses_normal_activation_and_pin_disarm(tmp_path):
    app = make_app(tmp_path)
    app.security_manager.disarm()
    protection_state.write_state(True)
    app.restore_protection()
    assert app.security_manager.is_armed
    app.motion_monitor.start_session.assert_called_once()
    assert "PROTECTION_RESTORED" in codes(app)
    assert "Koruma önceki oturumdan geri yüklendi" in app.status_var.set.call_args.args[0]
    app.security_manager.disarm()
    app.on_disarmed()
    assert protection_state.read_state() is False


def test_restore_corrupt_state(tmp_path):
    app = make_app(tmp_path)
    app.security_manager.disarm()
    protection_state.default_path().write_bytes(b"broken")
    app.restore_protection()
    assert app.security_manager.is_armed
    assert "PROTECTION_STATE_CORRUPT" in codes(app)
    assert protection_state.read_state() is True


def test_restore_skips_missing_and_disarmed_state(tmp_path):
    app = make_app(tmp_path)
    app.security_manager.disarm()
    app.restore_protection()
    protection_state.write_state(False)
    app.restore_protection()
    assert not app.security_manager.is_armed
    app.motion_monitor.start_session.assert_not_called()


def test_write_failure_keeps_protection_and_logs_generic_event(tmp_path, monkeypatch):
    app = make_app(tmp_path)
    monkeypatch.setattr(protection_state, "write_state", Mock(side_effect=OSError("private")))
    app.activate_protection()
    assert app.security_manager.is_armed
    record = next(event for event in app.event_store.recent() if event.code == "PROTECTION_STATE_WRITE_FAILED")
    assert record.message == "Koruma durumu kaydedilemedi"
