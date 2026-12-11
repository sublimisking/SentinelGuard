import threading
import wave
from unittest.mock import Mock, call

import pytest

from sentinelguard.app import SentinelGuardApp
from sentinelguard.core import alarm_manager
from sentinelguard.core.event_store import EventStore


@pytest.fixture
def alarm(monkeypatch, tmp_path):
    sound_path = tmp_path / "alarm.wav"
    sound_path.touch()
    monkeypatch.setattr(alarm_manager, "get_alarm_sound_path", lambda: sound_path)
    winsound = Mock(
        SND_FILENAME=1, SND_ASYNC=2, SND_LOOP=4, SND_NODEFAULT=8
    )
    com = Mock()
    volume = Mock()
    volume.GetMasterVolumeLevelScalar.return_value = 0.4
    volume.GetMute.return_value = 1
    audio_utilities = Mock()
    audio_utilities.GetSpeakers.return_value.EndpointVolume = volume
    monkeypatch.setattr(alarm_manager, "winsound", winsound)
    monkeypatch.setattr(alarm_manager, "comtypes", com)
    monkeypatch.setattr(alarm_manager, "AudioUtilities", audio_utilities)
    audio = Mock()
    manager = alarm_manager.AlarmManager(audio)
    playing = threading.Event()

    def play(path, flags):
        if path is not None:
            playing.set()

    winsound.PlaySound.side_effect = play
    yield manager, audio, winsound, com, volume, sound_path, playing
    manager.stop_alarm()


def issue_codes(manager):
    return [code for code, _ in manager.drain_issues()]


def test_normal_playback_and_cleanup(alarm):
    manager, audio, sound, com, volume, path, playing = alarm
    manager.start_alarm()
    assert playing.wait(1)
    manager.stop_alarm()

    audio.switch_to_selected_speaker.assert_called_once_with()
    assert sound.PlaySound.call_args_list == [call(str(path), 15), call(None, 0)]
    audio.restore_previous_output.assert_called_once_with()
    volume.SetMasterVolumeLevelScalar.assert_called_with(0.4, None)
    volume.SetMute.assert_called_with(1, None)
    com.CoUninitialize.assert_called_once_with()
    assert not manager.alarm_active
    assert manager.drain_issues() == []


def test_missing_speaker_uses_default_output(alarm):
    manager, audio, _, _, _, _, playing = alarm
    audio.switch_to_selected_speaker.side_effect = RuntimeError("device ID")
    manager.start_alarm()
    assert playing.wait(1)
    manager.stop_alarm()
    assert issue_codes(manager) == ["ALARM_DEGRADED"]


def test_missing_wav_uses_beep_and_stops(alarm):
    manager, _, sound, _, _, path, _ = alarm
    path.unlink()
    beeping = threading.Event()

    def beep(frequency, duration):
        beeping.set()
        manager.stop_event.wait(0.01)

    sound.Beep.side_effect = beep
    manager.start_alarm()
    assert beeping.wait(1)
    manager.stop_event.set()
    manager.alarm_thread.join(1)
    assert not manager.alarm_thread.is_alive()
    sound.Beep.assert_any_call(2500, 300)
    assert issue_codes(manager) == ["ALARM_DEGRADED"]


def test_all_playback_methods_fail(alarm):
    manager, _, sound, _, _, _, _ = alarm
    sound.PlaySound.side_effect = [RuntimeError(), None]
    sound.Beep.side_effect = RuntimeError
    sound.MessageBeep.side_effect = RuntimeError
    manager.start_alarm()
    manager.alarm_thread.join(1)
    assert not manager.alarm_thread.is_alive()
    sound.MessageBeep.assert_called_once_with()
    assert sound.PlaySound.call_args_list[-1] == call(None, 0)
    assert issue_codes(manager) == [
        "ALARM_DEGRADED", "ALARM_DEGRADED", "ALARM_FAILED"
    ]


def test_com_initialization_failure_still_plays_wav(alarm):
    manager, audio, _, com, volume, _, playing = alarm
    com.CoInitialize.side_effect = RuntimeError
    manager.start_alarm()
    assert playing.wait(1)
    manager.stop_alarm()
    audio.switch_to_selected_speaker.assert_not_called()
    volume.GetMasterVolumeLevelScalar.assert_not_called()
    com.CoUninitialize.assert_not_called()
    assert issue_codes(manager) == ["ALARM_DEGRADED"]


def test_volume_setup_failure_still_plays_wav(alarm):
    manager, _, _, _, volume, _, playing = alarm
    volume.SetMasterVolumeLevelScalar.side_effect = [RuntimeError(), None]
    manager.start_alarm()
    assert playing.wait(1)
    assert not manager.stop_event.is_set()
    assert manager.drain_issues() == [("ALARM_DEGRADED", "Siren sesi ayarlanamadı")]
    manager.stop_alarm()
    volume.SetMasterVolumeLevelScalar.assert_called_with(0.4, None)
    volume.SetMute.assert_called_with(1, None)
    assert manager.drain_issues() == []


def test_message_beep_plays_when_beep_fails(alarm):
    manager, _, sound, _, _, path, _ = alarm
    path.unlink()
    sound.Beep.side_effect = RuntimeError
    playing = threading.Event()
    sound.MessageBeep.side_effect = playing.set
    manager.start_alarm()
    assert playing.wait(1)
    manager.stop_alarm()
    sound.MessageBeep.assert_called_once_with()
    assert issue_codes(manager) == ["ALARM_DEGRADED", "ALARM_DEGRADED"]


def test_restore_failures_do_not_skip_remaining_cleanup(alarm):
    manager, audio, _, com, volume, _, playing = alarm
    manager.start_alarm()
    assert playing.wait(1)
    volume.SetMasterVolumeLevelScalar.side_effect = RuntimeError
    audio.restore_previous_output.side_effect = RuntimeError
    com.CoUninitialize.side_effect = RuntimeError
    manager.stop_alarm()
    volume.SetMute.assert_called_with(1, None)
    assert not manager.alarm_active
    assert issue_codes(manager) == ["ALARM_RESTORE_FAILED"] * 3


def test_volume_monitor_failure_keeps_wav_playing(alarm):
    manager, _, sound, _, volume, path, _ = alarm
    volume.GetMasterVolumeLevelScalar.side_effect = [0.4, RuntimeError()]
    recorded = threading.Event()
    original_warn = alarm_manager.logger.warning

    def warn(*args):
        original_warn(*args)
        recorded.set()

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(alarm_manager.logger, "warning", warn)
        manager.start_alarm()
        assert recorded.wait(1)
        sound.PlaySound.assert_called_once_with(str(path), 15)
        assert manager.alarm_thread.is_alive()
        manager.stop_alarm()
    assert sound.PlaySound.call_args_list == [call(str(path), 15), call(None, 0)]
    assert issue_codes(manager) == ["ALARM_DEGRADED"]


def test_stop_alarm_times_out_and_attempts_emergency_stop(alarm, monkeypatch):
    manager, _, sound, _, _, _, _ = alarm
    assert manager.STOP_TIMEOUT == 3.0
    monkeypatch.setattr(manager, "STOP_TIMEOUT", 0.01)
    release = threading.Event()
    thread = threading.Thread(target=release.wait, args=(1,))
    join = Mock(wraps=thread.join)
    monkeypatch.setattr(thread, "join", join)
    manager.alarm_thread = thread
    thread.start()
    try:
        manager.stop_alarm()
        join.assert_called_once_with(timeout=0.01)
        assert thread.is_alive()
        sound.PlaySound.assert_called_once_with(None, 0)
        assert issue_codes(manager) == ["ALARM_DEGRADED"]
    finally:
        release.set()
        thread.join(1)


@pytest.mark.parametrize("with_store", [True, False])
def test_app_tick_drains_alarm_issues(alarm, tmp_path, with_store):
    manager, _, _, com, _, _, playing = alarm
    com.CoInitialize.side_effect = RuntimeError
    manager.start_alarm()
    assert playing.wait(1)
    manager.stop_alarm()

    app = SentinelGuardApp.__new__(SentinelGuardApp)
    app._reset_alarm_session()
    app.closed = False
    app.alarm_manager = manager
    app.event_store = EventStore(tmp_path / "events.db") if with_store else None
    app.security_manager = Mock(is_armed=False)
    app.root = Mock()
    app.tick()

    if with_store:
        assert [(event.code, event.category) for event in app.get_recent_events()] == [
            ("ALARM_DEGRADED", "alarm")
        ]
    assert manager.drain_issues() == []
    app.root.after.assert_called_once()


def test_start_alarm_keeps_running_thread(alarm):
    manager, audio, sound, _, _, path, playing = alarm
    manager.start_alarm()
    thread = manager.alarm_thread
    assert playing.wait(1)
    manager.start_alarm()
    assert manager.alarm_thread is thread
    audio.switch_to_selected_speaker.assert_called_once_with()
    sound.PlaySound.assert_called_once_with(str(path), 15)


def test_restart_after_stop_timeout(alarm, monkeypatch):
    manager, audio, sound, com, volume, path, playing = alarm
    monkeypatch.setattr(manager, "STOP_TIMEOUT", 0.01)
    entered = threading.Event()
    release = threading.Event()

    def blocked_switch():
        entered.set()
        release.wait()

    audio.switch_to_selected_speaker.side_effect = blocked_switch
    manager.start_alarm()
    old_thread = manager.alarm_thread
    old_event = manager.stop_event
    new_thread = None
    try:
        assert entered.wait(1)
        manager.stop_alarm()
        assert old_thread.is_alive()
        assert manager.alarm_thread is None
        assert not manager.alarm_active
        assert issue_codes(manager) == ["ALARM_DEGRADED"]
        sound.PlaySound.assert_called_once_with(None, 0)
        sound.PlaySound.reset_mock()

        audio.switch_to_selected_speaker.side_effect = None
        manager.start_alarm()
        new_thread = manager.alarm_thread
        assert new_thread is not old_thread
        assert manager.stop_event is not old_event
        assert playing.wait(1)
        release.set()
        old_thread.join(1)
        assert not old_thread.is_alive()
        assert new_thread.is_alive()
        assert manager.alarm_active
        sound.PlaySound.assert_called_once_with(str(path), 15)
        audio.restore_previous_output.assert_not_called()
        com.CoUninitialize.assert_called_once_with()
        assert call(0.4, None) not in volume.SetMasterVolumeLevelScalar.call_args_list
    finally:
        release.set()
        old_thread.join(1)
        monkeypatch.setattr(manager, "STOP_TIMEOUT", 1)
        manager.stop_alarm()
        if new_thread is not None:
            assert not new_thread.is_alive()


@pytest.mark.parametrize("restart", [False, True])
def test_detached_worker_cleanup_after_volume_setup(alarm, monkeypatch, restart):
    manager, audio, sound, _, volume, path, playing = alarm
    monkeypatch.setattr(manager, "STOP_TIMEOUT", 0)
    entered = threading.Event()
    release = threading.Event()
    current_level = 0.4

    def set_volume(level, context):
        nonlocal current_level
        current_level = level
        if level == 1.0 and not entered.is_set():
            entered.set()
            release.wait()

    volume.SetMasterVolumeLevelScalar.side_effect = set_volume
    volume.GetMasterVolumeLevelScalar.side_effect = lambda: current_level
    manager.start_alarm()
    old_thread = manager.alarm_thread
    try:
        assert entered.wait(2)
        assert current_level == 1.0
        volume.SetMute.assert_called_once_with(0, None)
        manager.stop_alarm()
        assert manager.alarm_thread is None
        assert issue_codes(manager) == ["ALARM_DEGRADED"]
        if restart:
            manager.start_alarm()
            assert playing.wait(2)

        release.set()
        old_thread.join(2)
        assert not old_thread.is_alive()
        if restart:
            assert sound.PlaySound.call_args_list == [call(None, 0), call(str(path), 15)]
            assert call(0.4, None) not in volume.SetMasterVolumeLevelScalar.call_args_list
            assert call(1, None) not in volume.SetMute.call_args_list
            audio.restore_previous_output.assert_not_called()
            assert issue_codes(manager) == ["ALARM_RESTORE_FAILED"]
            assert manager.alarm_active
        else:
            assert sound.PlaySound.call_args_list == [call(None, 0), call(None, 0)]
            volume.SetMasterVolumeLevelScalar.assert_called_with(0.4, None)
            assert current_level == 0.4
            volume.SetMute.assert_called_with(1, None)
            audio.restore_previous_output.assert_called_once_with()
            assert manager.drain_issues() == []
            assert not manager.alarm_active
    finally:
        release.set()
        old_thread.join(2)
        monkeypatch.setattr(manager, "STOP_TIMEOUT", 2)
        manager.stop_alarm()


def test_start_alarm_returns_while_output_restore_is_blocked(alarm):
    manager, audio, _, _, _, _, playing = alarm
    entered = threading.Event()
    release = threading.Event()
    started = threading.Event()

    def restore_output():
        entered.set()
        release.wait()

    def restart():
        manager.start_alarm()
        started.set()

    audio.restore_previous_output.side_effect = restore_output
    manager.start_alarm()
    old_thread = manager.alarm_thread
    starter = threading.Thread(target=restart)
    try:
        assert playing.wait(2)
        manager.stop_event.set()
        assert entered.wait(2)
        starter.start()
        assert started.wait(2)
        assert manager.alarm_thread is not old_thread
    finally:
        release.set()
        if starter.ident is not None:
            starter.join(2)
        old_thread.join(2)
        manager.stop_alarm()


@pytest.mark.parametrize("failing_drain", ["photo", "alarm"])
def test_app_tick_drain_failure_does_not_trigger_sensor_alarm(failing_drain, capsys):
    app = SentinelGuardApp.__new__(SentinelGuardApp)
    app._reset_alarm_session()
    app.closed = False
    app.monitor_fault = False
    app.security_manager = Mock(is_armed=False)
    app.alarm_manager = Mock()
    app.alarm_manager.drain_issues.return_value = []
    app._drain_photo_results = Mock()
    app._log_event = Mock()
    app.root = Mock()
    drain = (
        app._drain_photo_results
        if failing_drain == "photo"
        else app.alarm_manager.drain_issues
    )
    drain.side_effect = RuntimeError("test drain error")

    app.tick()

    app._drain_photo_results.assert_called_once_with()
    app.alarm_manager.drain_issues.assert_called_once_with()
    app.alarm_manager.start_alarm.assert_not_called()
    app._log_event.assert_not_called()
    assert not app.monitor_fault
    assert "test drain error" in capsys.readouterr().out
    app.root.after.assert_called_once_with(50, app.tick)


def test_instant_beep_is_throttled_and_stops(alarm, monkeypatch):
    manager, _, sound, _, _, path, _ = alarm
    path.unlink()
    beeping = threading.Event()
    sound.Beep.side_effect = lambda *_: beeping.set()
    monkeypatch.setattr(manager, "STOP_TIMEOUT", 1)
    manager.start_alarm()
    thread = manager.alarm_thread
    assert beeping.wait(1)
    threading.Event().wait(0.5)
    manager.stop_alarm()
    assert not thread.is_alive()
    assert 1 < sound.Beep.call_count < 50


def test_alarm_issues_exclude_private_error_details(alarm, caplog):
    manager, audio, sound, _, _, _, _ = alarm
    private_path = r"C:\gizli\yol"
    device_id = "{device-id-123}"
    error = RuntimeError(f"{private_path} {device_id}")
    audio.switch_to_selected_speaker.side_effect = error
    sound.PlaySound.side_effect = error
    sound.Beep.side_effect = error
    sound.MessageBeep.side_effect = error
    audio.restore_previous_output.side_effect = error
    manager.start_alarm()
    manager.alarm_thread.join(1)
    assert not manager.alarm_thread.is_alive()
    issues = manager.drain_issues()
    assert {code for code, _ in issues} == {
        "ALARM_DEGRADED", "ALARM_FAILED", "ALARM_RESTORE_FAILED"
    }
    for private_value in (private_path, device_id):
        assert all(private_value not in message for _, message in issues)
        assert private_value not in caplog.text


def test_thread_start_failure_leaves_alarm_stoppable(alarm, monkeypatch):
    manager = alarm[0]
    monkeypatch.setattr("threading.Thread.start", Mock(side_effect=RuntimeError("thread")))
    with pytest.raises(RuntimeError, match="thread"):
        manager.start_alarm()
    assert manager.alarm_active is False
    manager.stop_alarm()


@pytest.mark.parametrize("truncated,packaged_fails", [(False, False), (False, True), (True, False)])
def test_custom_failure_uses_packaged_then_beep(alarm, truncated, packaged_fails):
    manager, _, sound, _, volume, packaged, playing = alarm
    custom = packaged.with_name("usb.wav")
    with wave.open(str(custom), "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x00" * 8)
    if truncated:
        custom.write_bytes(custom.read_bytes()[:-2])

    def play(path, flags):
        if (not truncated and path == str(custom)) or (packaged_fails and path == str(packaged)):
            raise RuntimeError
        if path:
            playing.set()

    sound.PlaySound.side_effect = play
    sound.Beep.side_effect = lambda *args: playing.set()
    monitoring = threading.Event()

    def get_mute():
        if playing.is_set():
            monitoring.set()
        return 0

    volume.GetMute.side_effect = get_mute
    manager.start_alarm(custom)
    assert monitoring.wait(2)
    assert not manager.stop_event.is_set()
    message = "Özel alarm sesi çalınamadı"
    if packaged_fails:
        message += ". Siren dosyası çalınamadı"
    assert manager.drain_issues() == [("ALARM_DEGRADED", message)]
    manager.stop_alarm()
    expected_calls = [] if truncated else [call(str(custom), 15)]
    expected_calls.extend([call(str(packaged), 15), call(None, 0)])
    assert sound.PlaySound.call_args_list == expected_calls
    assert manager.drain_issues() == []
    assert sound.Beep.called == packaged_fails
