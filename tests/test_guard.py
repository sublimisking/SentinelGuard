import subprocess
import sys
import threading
import time
from unittest.mock import Mock

import pytest

from sentinelguard import __main__ as entry
from sentinelguard.app import HANDOVER_SECONDS, SentinelGuardApp
from sentinelguard.core import guard, protection_state
from sentinelguard.core.security_manager import SecurityManager

real_start, real_alive = guard.start, guard.alive


@pytest.fixture
def victim():
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield process
    process.kill()
    process.wait()


def watch_in_thread(pid):
    result = []
    watch = lambda pid: result.append(guard.watch(pid)) or result[-1]
    thread = threading.Thread(target=guard.run, args=(pid, watch, Mock()))
    thread.start()
    return thread, result


def wait_until(condition, seconds=5):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.02)


def test_killed_while_armed_is_reported(victim):
    protection_state.write_state(True)
    thread, result = watch_in_thread(victim.pid)
    wait_until(lambda: real_alive(victim.pid))

    victim.kill()
    thread.join(5)

    assert result == [True]
    assert not real_alive(victim.pid)


def test_disarm_ends_the_watch_without_a_siren(victim):
    protection_state.write_state(True)
    thread, result = watch_in_thread(victim.pid)
    wait_until(lambda: real_alive(victim.pid))

    protection_state.write_state(False)
    thread.join(5)

    assert result == [False]


def test_process_that_died_before_the_watch_started(victim):
    protection_state.write_state(True)
    victim.kill()
    victim.wait()

    assert guard.watch(victim.pid) is True


@pytest.mark.parametrize("content", [None, "{broken", '{"armed": "no"}'])
def test_deleted_or_broken_state_does_not_silence_the_guard(victim, content):
    if content is not None:
        protection_state.default_path().write_text(content)
    victim.kill()
    victim.wait()

    assert guard.watch(victim.pid) is True


def test_second_guard_for_the_same_app_leaves(victim):
    protection_state.write_state(True)
    thread, _ = watch_in_thread(victim.pid)
    wait_until(lambda: real_alive(victim.pid))

    second = Mock()
    guard.run(victim.pid, second, Mock())
    second.assert_not_called()
    assert real_alive(victim.pid)

    protection_state.write_state(False)
    thread.join(5)


class Clock:
    """sleep cagrildikca ilerler; verilen anda bir isi yapar."""

    def __init__(self, at=None, action=None):
        self.now, self.at, self.action = 0.0, at, action

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        if self.at is not None and self.now >= self.at:
            self.at = None
            self.action()


def test_siren_plays_until_the_reopened_app_is_armed():
    protection_state.write_state(True)
    siren = Mock(alarm_active=True)
    spawn = Mock(return_value=Mock(poll=Mock(return_value=None)))
    clock = Clock(2.0, lambda: protection_state.write_state(True))

    guard.respond(7, lambda: siren, spawn, clock, clock.sleep)

    spawn.assert_called_once_with(guard.REVIVE_ARG, "7")
    siren.stop_alarm.assert_called_once()
    assert clock.now >= 2.0


def test_guard_counts_as_alive_until_its_siren_has_stopped():
    seen = []
    guard.run(424242, lambda pid: True, lambda pid: seen.append(real_alive(pid)))

    assert seen == [True]
    assert not real_alive(424242)


def test_app_siren_waits_for_the_old_guard_but_not_forever(app):
    app.root = Mock()
    app.alarm_after_kill(42)
    assert app.security_manager.alarm_cause is None
    app.root.after.assert_called_once_with(50, app.alarm_after_kill, 42, 0.05)

    app.alarm_after_kill(42, HANDOVER_SECONDS)
    assert app.security_manager.alarm_cause == "APP_KILLED"


def test_app_that_keeps_closing_is_reopened_a_limited_number_of_times():
    protection_state.write_state(True)
    siren = Mock(alarm_active=True)
    spawn = Mock(return_value=Mock(poll=Mock(return_value=1)))
    clock = Clock(60.0, lambda: protection_state.write_state(False))

    guard.respond(7, lambda: siren, spawn, clock, clock.sleep)

    assert spawn.call_count == guard.MAX_REVIVES
    assert clock.now >= 60.0  # siren uygulama acilmasa da surer


def test_failed_siren_and_failed_launch_do_not_end_the_guard():
    protection_state.write_state(True)
    spawn = Mock(side_effect=OSError("x"))
    clock = Clock(20.0, lambda: protection_state.write_state(True))

    guard.respond(7, Mock(side_effect=RuntimeError("ses yok")), spawn, clock, clock.sleep)

    assert spawn.call_count == guard.MAX_REVIVES


def test_siren_that_dies_is_started_again():
    protection_state.write_state(True)
    siren = Mock(alarm_active=False)
    clock = Clock(0.3, lambda: protection_state.write_state(True))

    guard.respond(7, lambda: siren, Mock(return_value=Mock(poll=Mock(return_value=None))), clock, clock.sleep)

    assert siren.start_alarm.called


def test_launcher_leaves_so_the_guard_is_not_in_the_app_process_tree(monkeypatch):
    spawn = Mock()
    monkeypatch.setattr(guard, "_spawn", spawn)

    assert guard.main([guard.LAUNCH_ARG, "42"]) == 0
    spawn.assert_called_once_with(guard.WATCH_ARG, "42")

    real_start(42)
    spawn.assert_called_with(guard.LAUNCH_ARG, "42")


def test_entry_point_picks_guard_app_or_revived_app(monkeypatch):
    main = Mock()
    monkeypatch.setattr("sentinelguard.main.main", main)
    monkeypatch.setattr(guard, "main", Mock(return_value=0))

    assert entry.run([guard.WATCH_ARG, "42"]) == 0
    main.assert_not_called()
    entry.run([])
    main.assert_called_with(revived_from=None)
    entry.run([guard.REVIVE_ARG, "42"])
    main.assert_called_with(revived_from=42)
    entry.run([guard.REVIVE_ARG, "x"])
    main.assert_called_with(revived_from=None)


def test_guard_does_not_load_the_interface_or_camera():
    code = "import sys, sentinelguard.__main__; print([m for m in ('cv2', 'customtkinter') if m in sys.modules])"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)

    assert result.stdout.strip() == "[]"


# --- Uygulama tarafi ---

@pytest.fixture
def app(monkeypatch):
    app = SentinelGuardApp.__new__(SentinelGuardApp)
    app.closed = False
    app.security_manager = SecurityManager(Mock())
    app.security_manager.arm()
    app._on_security_event = Mock()
    app.show_pin_window = Mock()
    app._log_event = Mock()
    app.now = 100.0
    monkeypatch.setattr("sentinelguard.app.time.monotonic", lambda: app.now)
    app._start_guard()
    return app


def codes(app):
    return [call.args[0] for call in app._log_event.call_args_list]


def test_lost_guard_starts_the_siren_and_a_new_guard(app):
    app._check_guard()
    assert app.security_manager.alarm_cause is None

    guard.alive.return_value = False
    app.now += 2
    app._check_guard()

    assert app.security_manager.alarm_cause == "APP_KILLED"
    app.show_pin_window.assert_called_once()
    assert guard.start.call_count == 2


def test_slow_guard_start_is_not_an_alarm(app):
    guard.alive.return_value = False
    app.now += 10
    app._check_guard()

    assert app.security_manager.alarm_cause is None
    assert codes(app) == []


def test_guard_that_never_starts_is_recorded_once_and_protection_stays(app):
    guard.alive.return_value = False
    for _ in range(3):
        app.now += 30
        app._check_guard()

    assert codes(app) == ["GUARD_UNAVAILABLE"]
    assert app.security_manager.is_armed and app.security_manager.alarm_cause is None


def test_revived_app_sounds_the_siren_only_when_armed(app):
    guard.alive.return_value = False
    app.alarm_after_kill(42)
    assert app.security_manager.alarm_cause == "APP_KILLED"

    app.security_manager.disarm()
    app.alarm_after_kill(42)
    assert app.security_manager.alarm_cause is None
