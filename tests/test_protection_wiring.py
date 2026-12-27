"""Bekci, kapak ve uyku izlemenin gercekten uygulamaya bagli oldugunu sinar."""
import logging
import time
from unittest.mock import Mock

import pytest

from sentinelguard.app import SLEEP_GAP_SECONDS, SecurityEventRouter, SentinelGuardApp
from sentinelguard.core import alarm_manager, audio_restore, guard, protection_state
from sentinelguard.core.security_manager import SecurityManager
from sentinelguard.monitors.lid_monitor import LidMonitor
from sentinelguard.monitors.usb_monitor import USBMonitor


@pytest.fixture
def app(tmp_path, monkeypatch):
    app = SentinelGuardApp.__new__(SentinelGuardApp)
    app.closed = False
    app.now = 1000.0
    monkeypatch.setattr("sentinelguard.app.time.monotonic", lambda: app.now)
    app.root, app.arm_button, app.status_var = Mock(), Mock(), Mock()
    app.pin_window = Mock(is_visible=False)
    app.audio_manager = Mock(settings_path=tmp_path / "settings.json")
    app.alarm_manager = Mock(alarm_active=False, drain_issues=Mock(return_value=[]))
    app.security_manager = SecurityManager(app.alarm_manager, clock=lambda: app.now)
    app.event_router = SecurityEventRouter(app.security_manager, app.show_pin_window, app._on_security_event)
    app.power_monitor, app.input_monitor, app.usb_monitor = Mock(), Mock(), Mock()
    app.motion_monitor = Mock(is_ready=True)
    app.power = Mock()
    app.lid_monitor = LidMonitor(app.event_router, app.power)
    app.get_usb_shield = Mock(return_value=False)
    app.get_sound = Mock(return_value=None)
    app._start_photo_capture = Mock()
    app._log_event = Mock()
    return app


def ticks(app, seconds):
    for _ in range(int(seconds * 2)):
        app.now += 0.5
        app.tick()


def test_arming_starts_guard_and_lid_watch_and_disarming_ends_both(app):
    app.activate_protection()

    guard.start.assert_called_once()
    app.power.subscribe.assert_called_once()
    app.power.keep_awake.assert_called_with(True)
    assert protection_state.read_state() is True

    app.security_manager.disarm()
    app.on_disarmed()

    app.power.unsubscribe.assert_called_once()
    app.power.keep_awake.assert_called_with(False)
    assert protection_state.read_state() is False


def test_quiet_protection_stays_quiet(app):
    app.activate_protection()
    ticks(app, 60)

    app.alarm_manager.start_alarm.assert_not_called()
    app.pin_window.show.assert_not_called()


def test_tick_notices_a_killed_guard(app):
    app.activate_protection()
    ticks(app, 3)
    guard.alive.return_value = False
    ticks(app, 3)

    app.alarm_manager.start_alarm.assert_called()
    app.pin_window.show.assert_called()


def test_tick_notices_a_closed_lid(app):
    app.activate_protection()
    on_lid = app.power.subscribe.call_args.args[0]
    on_lid(True)
    ticks(app, 1)
    on_lid(False)
    ticks(app, 1)

    assert app.security_manager.alarm_cause == "LID_CLOSED"
    app.alarm_manager.start_alarm.assert_called()


def test_tick_notices_waking_up_and_the_siren_follows_after_ten_seconds(app):
    app.activate_protection()
    ticks(app, 1)
    app.now += SLEEP_GAP_SECONDS + 30
    app.tick()

    app.pin_window.show.assert_called_once()
    app.alarm_manager.start_alarm.assert_not_called()
    ticks(app, 11)
    app.alarm_manager.start_alarm.assert_called()


def test_guard_is_not_started_when_the_armed_state_could_not_be_saved(app, monkeypatch):
    monkeypatch.setattr(protection_state, "write_state", Mock(side_effect=OSError("dolu")))
    app.activate_protection()

    guard.start.assert_not_called()
    assert app.security_manager.is_armed
    assert "GUARD_UNAVAILABLE" in [call.args[0] for call in app._log_event.call_args_list]


def test_reopened_app_always_reaches_the_pin_window(app):
    """Sensor yok, PIN kaydi kilitlenemiyor: siren yine PIN ile susturulabilmeli."""
    for name in ("power", "input", "usb", "motion"):
        getattr(app, f"{name}_monitor").start_session.side_effect = OSError("yok")
    app._lock_pin_record = Mock(side_effect=OSError("kilitli"))
    protection_state.write_state(True)

    app.restore_protection(after_kill=True)
    guard.alive.return_value = False
    app.alarm_after_kill(42)

    assert app.security_manager.alarm_cause == "APP_KILLED"
    app.pin_window.show.assert_called_once()


def test_normal_arming_without_sensors_is_still_refused(app):
    for name in ("power", "input", "usb", "motion"):
        getattr(app, f"{name}_monitor").start_session.side_effect = OSError("yok")
    app.activate_protection()

    assert not app.security_manager.is_armed
    guard.start.assert_not_called()


# --- Gunluk ve ses ayari ---

def test_usb_device_id_is_not_logged(caplog):
    caplog.set_level(logging.DEBUG)
    monitor = USBMonitor(Mock())
    monitor.enabled = True
    monitor.handle_usb_event("USB_CONNECTED", r"USB\VID_1234&PID_5678\SERIAL-99")

    assert "USB_CONNECTED" in caplog.text
    assert "SERIAL-99" not in caplog.text and "VID_1234" not in caplog.text


def test_state_write_survives_a_reader(monkeypatch):
    protection_state.write_state(True)
    real, failures = protection_state.os.replace, [PermissionError(), PermissionError()]

    def replace(*args):
        if failures:
            raise failures.pop()
        return real(*args)

    monkeypatch.setattr(protection_state.os, "replace", replace)
    monkeypatch.setattr(protection_state.time, "sleep", Mock())
    protection_state.write_state(False)

    assert protection_state.read_state() is False


class Speaker:
    id = "hoparlor"

    def __init__(self, level):
        self.level, self.mute = level, 0
        self.EndpointVolume = self

    def GetMasterVolumeLevelScalar(self):
        return self.level

    def SetMasterVolumeLevelScalar(self, level, _):
        self.level = level

    def GetMute(self):
        return self.mute

    def SetMute(self, mute, _):
        self.mute = mute


@pytest.fixture
def speaker(monkeypatch):
    """Ses seviyesi 0.3 olan hoparlor; siren gercekten calmaz."""
    speaker = Speaker(0.3)
    utilities = Mock(GetSpeakers=lambda: speaker)
    monkeypatch.setattr(alarm_manager, "comtypes", Mock())
    monkeypatch.setattr(alarm_manager, "winsound", Mock(SND_FILENAME=1, SND_ASYNC=2, SND_LOOP=4, SND_NODEFAULT=8))
    monkeypatch.setattr(alarm_manager, "AudioUtilities", utilities)
    monkeypatch.setattr(audio_restore, "AudioUtilities", utilities)
    return speaker


def play(siren):
    alarm_manager.winsound.PlaySound.reset_mock()
    siren.start_alarm()
    end = time.monotonic() + 5
    while not alarm_manager.winsound.PlaySound.called and time.monotonic() < end:
        time.sleep(0.01)
    return siren


def killed_siren(speaker):
    """Oldurulen surecin biraktigi hal: ses %100, asil deger diskte."""
    play(alarm_manager.AlarmManager(Mock(), restore_on_stop=False)).stop_alarm()
    assert speaker.level == 1.0
    assert audio_restore.load()["volume"] == 0.3


def test_volume_survives_a_process_killed_during_its_siren(speaker):
    killed_siren(speaker)

    play(alarm_manager.AlarmManager(Mock())).stop_alarm()

    assert speaker.level == 0.3
    assert audio_restore.load() == {}


def test_guard_stopping_does_not_touch_the_app_siren(speaker):
    guard_siren = play(alarm_manager.AlarmManager(Mock(), restore_on_stop=False))
    app_siren = play(alarm_manager.AlarmManager(Mock()))

    guard_siren.stop_alarm()
    assert speaker.level == 1.0
    assert audio_restore.load()["volume"] == 0.3

    app_siren.stop_alarm()
    assert speaker.level == 0.3


def test_failed_restore_keeps_the_record_for_the_next_try(speaker):
    broken = Mock(restore_previous_output=Mock(side_effect=OSError("yok")))
    play(alarm_manager.AlarmManager(broken)).stop_alarm()
    assert audio_restore.load()["volume"] == 0.3

    audio_restore.finish(Mock())
    assert audio_restore.load() == {}


def test_stop_during_the_speaker_switch_keeps_the_record(speaker):
    killed_siren(speaker)
    siren = alarm_manager.AlarmManager(Mock())
    siren.audio_manager.switch_to_selected_speaker = lambda: siren.stop_event.set()
    siren.start_alarm()
    siren.alarm_thread.join(5)

    assert audio_restore.load()["volume"] == 0.3


def test_leftover_is_restored_when_the_app_opens_unprotected(app, speaker):
    killed_siren(speaker)
    protection_state.write_state(False)

    app.restore_protection()

    assert speaker.level == 0.3
    assert audio_restore.load() == {}


def test_leftover_is_restored_on_disarm(app, speaker):
    app.activate_protection()
    killed_siren(speaker)
    app.security_manager.disarm()
    app.on_disarmed()

    assert speaker.level == 0.3


def test_volume_the_user_changed_is_left_alone(speaker):
    killed_siren(speaker)
    speaker.level = 0.5

    audio_restore.finish(Mock())

    assert speaker.level == 0.5
    assert audio_restore.load() == {}


def test_siren_speaker_is_restored_even_when_headphones_are_the_default(speaker, monkeypatch):
    killed_siren(speaker)
    headphones = Speaker(0.8)
    headphones.id = "kulaklik"
    monkeypatch.setattr(audio_restore, "AudioUtilities", Mock(
        GetSpeakers=lambda: headphones, GetAllDevices=lambda: [headphones, speaker]))

    audio_restore.finish(Mock())

    assert (speaker.level, headphones.level) == (0.3, 0.8)


def test_failed_output_restore_does_not_block_the_next_speaker_switch(speaker):
    audio_restore.remember(outputs={"0": "eski"})
    audio = Mock(restore_previous_output=Mock(side_effect=RuntimeError("aygit yok")))

    audio_restore.finish(audio)

    assert audio.previous_outputs is None
    assert audio_restore.load() == {"outputs": {"0": "eski"}}


def test_real_guard_siren_never_restores(monkeypatch):
    created = Mock()
    monkeypatch.setattr(alarm_manager, "AlarmManager", created)
    guard._start_siren()

    assert created.call_args.kwargs == {"restore_on_stop": False}
