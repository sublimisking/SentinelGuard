"""USB listener testleri: callback kuyruktan ana thread'de islenir.

USBEventListener.on_device_change() artik sadece olayi kaydedebilir;
gercek callback'in cagirilmasi process_events() sonrasinda dogrulanir.
"""

from types import SimpleNamespace

import win32con

from sentinelguard.monitors.usb_event_listener import USBEventListener


def _emit_test_notification(monkeypatch, change_code):
    received_events = []
    listener = USBEventListener(
        lambda event_type, device_path: received_events.append(
            (event_type, device_path)
        )
    )

    fake_device = SimpleNamespace(
        devicetype=win32con.DBT_DEVTYP_DEVICEINTERFACE,
        name="USB_DEVICE_1",
    )

    monkeypatch.setattr(
        "sentinelguard.monitors.usb_event_listener."
        "win32gui_struct.UnpackDEV_BROADCAST",
        lambda lparam: fake_device,
    )

    result = listener.on_device_change(
        0,
        win32con.WM_DEVICECHANGE,
        change_code,
        123,
    )
    assert result == 1

    # Yeni implementasyonda olay USB thread'inden kuyruğa atilir,
    # uygulamanin ana dongusu bu metotla callback'i calistirir.
    listener.process_events()
    return received_events


def test_usb_arrival_calls_callback(monkeypatch):
    assert _emit_test_notification(
        monkeypatch, win32con.DBT_DEVICEARRIVAL
    ) == [("USB_CONNECTED", "USB_DEVICE_1")]


def test_usb_removal_calls_callback(monkeypatch):
    assert _emit_test_notification(
        monkeypatch, win32con.DBT_DEVICEREMOVECOMPLETE
    ) == [("USB_DISCONNECTED", "USB_DEVICE_1")]


def test_invalid_usb_notifications_are_ignored(monkeypatch):
    received_events = []
    listener = USBEventListener(
        lambda event_type, path: received_events.append((event_type, path))
    )

    result = listener.on_device_change(
        0,
        win32con.WM_DEVICECHANGE,
        0xDEADBEEF,
        123,
    )
    assert result == 1
    listener.process_events()
    assert received_events == []


def _rescan_listener(monkeypatch, known, present_seq):
    received = []
    listener = USBEventListener(lambda t, p: received.append((t, p)))
    listener._known = None if known is None else {k.casefold() for k in known}
    seq = iter(present_seq)

    def fake():
        item = next(seq)
        if isinstance(item, Exception):
            raise item
        return set(item)

    monkeypatch.setattr(
        "sentinelguard.monitors.usb_event_listener.present_usb_ids", fake
    )
    clock = [0.0]

    def change():
        # lparam 0: erken donusten ONCE islenmeli.
        assert listener.on_device_change(
            0, win32con.WM_DEVICECHANGE, 0x0007, 0
        ) == 1
        clock[0] += 10
        listener._rescan_if_needed(clock[0])
        listener.process_events()

    return listener, received, change


def test_devnodes_changed_new_id_queues_one_event(monkeypatch):
    _, received, change = _rescan_listener(
        monkeypatch, {"USB\\A"}, [{"USB\\A", "USB\\VID_09DA&PID_000A\\1"}]
    )
    change()
    assert received == [("USB_CONNECTED", "USB\\VID_09DA&PID_000A\\1")]


def test_devnodes_changed_without_new_id_is_silent(monkeypatch):
    _, received, change = _rescan_listener(monkeypatch, {"USB\\A"}, [{"USB\\A"}])
    change()
    assert received == []


def test_replugged_id_alerts_again(monkeypatch):
    _, received, change = _rescan_listener(
        monkeypatch, {"USB\\A"}, [{"USB\\A", "USB\\B"}, {"USB\\A"}, {"USB\\A", "USB\\B"}]
    )
    change()
    change()
    change()
    assert received == [("USB_CONNECTED", "USB\\B")] * 2


def test_failed_enumeration_stays_pending_then_emits(monkeypatch, capsys):
    listener, received, _ = _rescan_listener(
        monkeypatch, {"USB\\A"},
        [OSError("CR=0x1A"), OSError("CR=0x1A"), {"USB\\A", "USB\\B"}],
    )
    listener.on_device_change(0, win32con.WM_DEVICECHANGE, 0x0007, 0)
    listener._rescan_if_needed(0.0)
    listener._rescan_if_needed(0.5)   # bekleme suresi icinde: denenmez
    listener._rescan_if_needed(1.0)   # ikinci hata, tekrar loglanmaz
    listener._rescan_if_needed(2.0)
    listener.process_events()
    assert received == [("USB_CONNECTED", "USB\\B")]
    assert capsys.readouterr().out.count("USB tarama hatasi") == 1


def test_failed_baseline_first_success_emits_nothing(monkeypatch):
    _, received, change = _rescan_listener(
        monkeypatch, None, [{"USB\\A"}, {"USB\\A", "USB\\B"}]
    )
    change()
    assert received == []
    change()
    assert received == [("USB_CONNECTED", "USB\\B")]


def _arrival(listener, monkeypatch, path):
    monkeypatch.setattr(
        "sentinelguard.monitors.usb_event_listener."
        "win32gui_struct.UnpackDEV_BROADCAST",
        lambda lparam: SimpleNamespace(
            devicetype=win32con.DBT_DEVTYP_DEVICEINTERFACE, name=path),
    )
    listener.on_device_change(
        0, win32con.WM_DEVICECHANGE, win32con.DBT_DEVICEARRIVAL, 123)


def test_arrival_then_rescan_is_one_event(monkeypatch):
    listener, received, change = _rescan_listener(
        monkeypatch, {"USB\\A"}, [{"USB\\A", "USB\\VID_1&PID_2\\SER"}]
    )
    _arrival(listener, monkeypatch,
             "\\\\?\\usb#vid_1&pid_2#ser#{a5dcbf10-6530-11d2-901f-00c04fb951ed}")
    change()
    assert received == [
        ("USB_CONNECTED",
         "\\\\?\\usb#vid_1&pid_2#ser#{a5dcbf10-6530-11d2-901f-00c04fb951ed}")]


def test_rescan_then_arrival_is_one_event(monkeypatch):
    listener, received, change = _rescan_listener(
        monkeypatch, {"USB\\A"}, [{"USB\\A", "USB\\VID_1&PID_2\\SER"}]
    )
    change()
    _arrival(listener, monkeypatch,
             "\\\\?\\usb#vid_1&pid_2#ser#{a5dcbf10-6530-11d2-901f-00c04fb951ed}")
    listener.process_events()
    assert received == [("USB_CONNECTED", "USB\\VID_1&PID_2\\SER")]


def test_composite_device_is_one_event(monkeypatch):
    _, received, change = _rescan_listener(
        monkeypatch, {"USB\\A"},
        [{"USB\\A", "USB\\VID_1&PID_2\\SER",
          "USB\\VID_1&PID_2&MI_00\\7&1", "USB\\VID_1&PID_2&MI_01\\7&2"}],
    )
    change()
    assert received == [("USB_CONNECTED", "USB\\VID_1&PID_2\\SER")]
