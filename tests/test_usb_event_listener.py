"""USB listener testleri: tek olay uretici devnode anlik goruntu farkidir."""

import time

import pytest
import win32con

from sentinelguard.monitors import usb_event_listener as mod
from sentinelguard.monitors.usb_event_listener import USBEventListener


def _listener(monkeypatch, known, seq):
    """known: taban ID'ler; seq: ardisik present_usb_ids sonuclari/hatalari."""
    received = []
    listener = USBEventListener(lambda t, p: received.append((t, p)))
    listener._known = {k.casefold(): k for k in known}
    listener.RETRY_SECONDS = 0
    listener.BASELINE_DELAY = 0
    it = iter(seq)

    def fake():
        item = next(it)
        if isinstance(item, Exception):
            raise item
        return set(item)

    monkeypatch.setattr(mod, "present_usb_ids", fake)
    return listener, received


def _scan(listener):
    assert listener.on_device_change(
        0, win32con.WM_DEVICECHANGE, 0x0007, 0) == 1
    listener._rescan_if_needed()
    listener.process_events()


def test_new_id_one_connected(monkeypatch):
    listener, got = _listener(monkeypatch, {"USB\\A"}, [{"USB\\A", "USB\\B"}])
    _scan(listener)
    assert got == [("USB_CONNECTED", "USB\\B")]


def test_two_new_ids_one_event_naming_both(monkeypatch):
    listener, got = _listener(monkeypatch, set(), [{"USB\\B", "USB\\A"}])
    _scan(listener)
    assert got == [("USB_CONNECTED", "USB\\A, USB\\B")]


def test_mi_only_new_node_is_connected(monkeypatch):
    listener, got = _listener(monkeypatch, {"USB\\A"}, [{"USB\\A", "USB\\V&MI_00\\1"}])
    _scan(listener)
    assert got == [("USB_CONNECTED", "USB\\V&MI_00\\1")]


def test_removed_id_one_disconnected(monkeypatch):
    listener, got = _listener(monkeypatch, {"USB\\A", "USB\\B"}, [{"USB\\A"}])
    _scan(listener)
    assert got == [("USB_DISCONNECTED", "USB\\B")]


def test_unchanged_snapshot_is_silent_and_case_insensitive(monkeypatch):
    listener, got = _listener(monkeypatch, {"USB\\a"}, [{"USB\\A"}])
    _scan(listener)
    assert got == []


def test_remove_then_readd(monkeypatch):
    listener, got = _listener(
        monkeypatch, {"USB\\A", "USB\\B"}, [{"USB\\A"}, {"USB\\A", "USB\\B"}])
    _scan(listener)
    _scan(listener)
    assert got == [("USB_DISCONNECTED", "USB\\B"), ("USB_CONNECTED", "USB\\B")]


def test_other_events_ignored(monkeypatch):
    listener, got = _listener(monkeypatch, set(), [])
    assert listener.on_device_change(
        0, win32con.WM_DEVICECHANGE, win32con.DBT_DEVICEARRIVAL, 123) == 1
    assert not listener._rescan.is_set()
    listener._rescan_if_needed()  # bekleyen yok -> present_usb_ids cagrilmaz
    assert got == []


def test_transient_failure_retries_then_emits(monkeypatch, caplog):
    listener, got = _listener(
        monkeypatch, {"USB\\A"}, [OSError("CR=0x1A"), OSError("CR=0x1A"), {"USB\\A", "USB\\B"}])
    listener.on_device_change(0, win32con.WM_DEVICECHANGE, 0x0007, 0)
    for _ in range(3):
        listener._rescan_if_needed()
    listener.process_events()
    assert got == [("USB_CONNECTED", "USB\\B")]
    assert sum("USB tarama hatasi" in m for m in caplog.messages) == 1
    assert listener._failures == 0


def test_five_failures_stop_loop_and_process_events_raises(monkeypatch):
    listener, _ = _listener(monkeypatch, set(), [OSError("CR=0x1A")] * 5)
    monkeypatch.setattr(listener, "_create_window", lambda: None)
    monkeypatch.setattr(listener, "_destroy_window", lambda: None)
    monkeypatch.setattr(mod.win32gui, "PumpWaitingMessages", lambda: 0)
    listener._rescan.set()
    listener._run()  # dongu 5. hatada kendiliginden cikmali
    with pytest.raises(RuntimeError):
        listener.process_events()


def _start_env(monkeypatch, seq):
    listener, got = _listener(monkeypatch, set(), seq)
    monkeypatch.setattr(listener, "_create_window", lambda: None)
    monkeypatch.setattr(listener, "_destroy_window", lambda: None)
    monkeypatch.setattr(mod.win32gui, "PumpWaitingMessages", lambda: 0)
    return listener, got


def test_device_added_between_baseline_and_first_loop(monkeypatch):
    listener, got = _start_env(monkeypatch, [{"USB\\A"}, {"USB\\A", "USB\\NEW"}])
    listener.start()
    try:
        deadline = time.monotonic() + 3
        while not got and time.monotonic() < deadline:
            listener.process_events()
            time.sleep(0.01)
    finally:
        listener.stop()
    assert got == [("USB_CONNECTED", "USB\\NEW")]


def test_baseline_fails_three_times_start_raises(monkeypatch):
    listener, _ = _start_env(monkeypatch, [OSError("x")] * 3)
    with pytest.raises(RuntimeError):
        listener.start()


def test_baseline_fails_once_start_ok(monkeypatch):
    listener, got = _start_env(monkeypatch, [OSError("x"), {"USB\\A"}, {"USB\\A"}])
    listener.start()
    listener.stop()
    assert got == []


def test_retry_deadline_counts_from_failed_scan_end(monkeypatch):
    listener, got = _listener(
        monkeypatch, {"USB\\A"}, [OSError("x"), {"USB\\A", "USB\\B"}])
    listener.RETRY_SECONDS = 1.0
    t = [100.0]
    listener._clock = lambda: t[0]
    real = mod.present_usb_ids

    def slow_fail():
        t[0] += 2.5  # yavas basarisiz tarama
        return real()

    monkeypatch.setattr(mod, "present_usb_ids", slow_fail)
    listener.on_device_change(0, win32con.WM_DEVICECHANGE, 0x0007, 0)
    listener._rescan_if_needed()
    assert listener._next_retry == 103.5
    t[0] = 103.0
    listener._rescan_if_needed()  # henuz erken
    assert got == [] and listener._failures == 1
    t[0] = 103.5
    listener._rescan_if_needed()
    listener.process_events()
    assert got == [("USB_CONNECTED", "USB\\B")]


def test_stop_during_retry_wait_is_prompt(monkeypatch):
    listener, _ = _start_env(monkeypatch, [{"USB\\A"}, OSError("x")])
    listener.RETRY_SECONDS = 60
    listener.start()
    deadline = time.monotonic() + 3
    while listener._failures == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert listener._failures == 1
    t0 = time.monotonic()
    listener.stop()
    assert time.monotonic() - t0 < 1.0
    assert listener._thread is None


def test_stop_then_start_resets_state(monkeypatch):
    listener, got = _start_env(
        monkeypatch, [{"USB\\A"}, {"USB\\A"}, {"USB\\B"}, {"USB\\B"}])
    listener.start()
    time.sleep(0.1)
    listener._failures = 3
    listener._events.put(("USB_CONNECTED", "STALE"))
    listener.stop()
    listener.start()
    time.sleep(0.1)
    listener.process_events()
    listener.stop()
    assert got == []
    assert listener._failures == 0
    assert set(listener._known) == {"usb\\b"}


def test_two_removed_ids_one_disconnected_naming_both(monkeypatch):
    listener, got = _listener(
        monkeypatch, {"USB\\A", "USB\\B", "USB\\C"}, [{"USB\\A"}])
    _scan(listener)
    assert got == [("USB_DISCONNECTED", "USB\\B, USB\\C")]
