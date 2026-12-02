"""MotionMonitor testleri: sahte kamera ve Mock event_router, gercek kamera yok."""

import itertools
import threading
import time
from unittest.mock import Mock

import numpy as np

from sentinelguard.monitors.motion_monitor import MotionMonitor

W, H = 160, 120


def _base() -> np.ndarray:
    # Bloklu doku: bulaniklastirmadan sonra da sahne ayirt edilir
    rng = np.random.default_rng(0)
    small = rng.integers(0, 256, size=(H // 10, W // 10), dtype=np.uint8)
    gray = np.kron(small, np.ones((10, 10), dtype=np.uint8))
    return np.dstack([gray, gray, gray])


def _changed() -> np.ndarray:
    # Kaldirma benzeri geometrik kayma (yalnizca parlaklik degisimi alarm degil)
    return np.roll(_base(), 60, axis=0)


class FakeCamera:
    """Ilk still_reads karede sabit sahne, sonra degismis sahne verir."""

    def __init__(self, still_reads=4, fail_after=None):
        self.still_reads = still_reads
        self.fail_after = fail_after
        self.reads = 0
        self.released = threading.Event()

    def read(self):
        self.reads += 1
        if self.fail_after is not None and self.reads > self.fail_after:
            return False, None
        frame = _base() if self.reads <= self.still_reads else _changed()
        return True, frame

    def release(self):
        self.released.set()


def wait_until(predicate, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


def make(camera=None, opener=None, clock=time.monotonic):
    router = Mock()
    camera = camera or FakeCamera()
    monitor = MotionMonitor(
        router,
        open_camera=opener or (lambda: camera),
        frame_interval=0.001,
        clock=clock,
        settle_seconds=0.0,
    )
    return monitor, router, camera


def monitor_threads():
    return [t for t in threading.enumerate() if t.name == "SentinelGuardMotion"]


def test_triggers_motion_event_on_main_thread_call_only():
    monitor, router, _ = make()
    monitor.start_session("high")
    try:
        assert wait_until(lambda: monitor._motion_flag.is_set())
        router.handle_event.assert_not_called()
        assert monitor.check_motion() is True
        router.handle_event.assert_called_once_with("MOTION_DETECTED")
    finally:
        monitor.stop_session()


def test_motion_event_sent_once_per_session():
    monitor, router, _ = make()
    monitor.start_session("high")
    try:
        assert wait_until(lambda: monitor._motion_flag.is_set())
        assert monitor.check_motion() is True
        assert monitor.check_motion() is False
        assert router.handle_event.call_count == 1
    finally:
        monitor.stop_session()


def test_camera_open_failure_sets_error_and_does_not_raise():
    def failing():
        raise RuntimeError("kamera yok")

    monitor, router, _ = make(opener=failing)
    monitor.start_session()
    try:
        assert wait_until(lambda: monitor._error is not None)
        assert monitor.take_error() == "kamera yok"
        assert monitor.take_error() is None
        assert monitor.check_motion() is False
        router.handle_event.assert_not_called()
    finally:
        monitor.stop_session()


def test_read_failures_mid_session_set_error_and_thread_survives():
    ticks = itertools.count()
    camera = FakeCamera(still_reads=1000, fail_after=2)
    monitor, _, _ = make(camera=camera, clock=lambda: float(next(ticks)))
    monitor.start_session()
    try:
        assert wait_until(lambda: monitor._error is not None)
        assert monitor.take_error()
        assert monitor.take_error() is None
        assert monitor.running
    finally:
        monitor.stop_session()


def test_long_read_failure_clears_latest_frame():
    ticks = itertools.count()
    camera = FakeCamera(still_reads=1000, fail_after=2)
    monitor, _, _ = make(camera=camera, clock=lambda: float(next(ticks)))
    monitor.start_session()
    try:
        assert wait_until(lambda: monitor._error is not None)
        # Alarm fotografi eski sahneyi gostermemeli
        assert monitor.latest_frame() is None
        assert monitor.running
    finally:
        monitor.stop_session()


def test_stop_session_releases_camera_and_joins():
    monitor, _, camera = make(camera=FakeCamera(still_reads=1000))
    monitor.start_session()
    assert wait_until(lambda: camera.reads > 0)
    monitor.stop_session()
    assert camera.released.is_set()
    assert not monitor.running
    assert monitor_threads() == []
    monitor.stop_session()  # ikinci cagri guvenli


def test_stop_session_safe_when_never_started():
    monitor, _, _ = make()
    monitor.stop_session()
    assert not monitor.running


def test_restart_after_stop_works_and_leaves_single_thread():
    monitor, _, _ = make(camera=FakeCamera(still_reads=1000))
    monitor.start_session()
    monitor.stop_session()
    monitor.start_session()
    monitor.start_session()  # calisirken tekrar: eskisi durdurulur
    try:
        assert wait_until(lambda: monitor.running)
        assert len(monitor_threads()) == 1
    finally:
        monitor.stop_session()
    assert monitor_threads() == []


def test_latest_frame_is_none_before_first_frame_and_a_copy_after():
    monitor, _, _ = make(camera=FakeCamera(still_reads=1000))
    assert monitor.latest_frame() is None
    monitor.start_session()
    assert wait_until(lambda: monitor.latest_frame() is not None)
    # Thread durunca _latest sabit kalir; kopya degilse asagidaki yazma sizar
    monitor.stop_session()
    frame = monitor.latest_frame()
    frame[:] = 0
    again = monitor.latest_frame()
    assert again is not frame
    assert again.max() > 0


def test_stale_thread_cannot_write_into_next_session():
    gate = threading.Event()
    calls = []

    def opener():
        calls.append(1)
        if len(calls) == 1:
            gate.wait(5.0)
            raise RuntimeError("gec basarisizlik")
        return FakeCamera(still_reads=10**9)

    router = Mock()
    monitor = MotionMonitor(
        router,
        open_camera=opener,
        frame_interval=0.001,
        settle_seconds=0.0,
        join_timeout=0.05,
    )
    monitor.start_session()
    assert wait_until(lambda: len(calls) == 1)
    old_thread = monitor._thread
    monitor.stop_session()  # eski thread open icinde takili
    assert old_thread.is_alive()
    monitor.start_session()
    try:
        assert wait_until(lambda: monitor.latest_frame() is not None)
        gate.set()
        old_thread.join(2.0)
        assert not old_thread.is_alive()
        assert monitor.take_error() is None
        assert monitor.check_motion() is False
        router.handle_event.assert_not_called()
    finally:
        gate.set()
        monitor.stop_session()


# --- Kamera kapatildi (lens orutuldu) ve alarm nedeni bilgisi ---


class CoveredCamera:
    """Ilk karelerde normal sahne, sonra tamamen siyah kare (lens orutuldu)."""

    def __init__(self, normal_reads=3):
        self.normal_reads = normal_reads
        self.reads = 0
        self.released = threading.Event()

    def read(self):
        self.reads += 1
        if self.reads <= self.normal_reads:
            return True, _base()
        return True, np.zeros((H, W, 3), dtype=np.uint8)

    def release(self):
        self.released.set()


def test_covered_camera_sends_camera_obstructed_not_motion():
    ticks = itertools.count()
    camera = CoveredCamera()
    monitor, router, _ = make(
        camera=camera, clock=lambda: next(ticks) * 0.3
    )
    monitor.start_session("medium")
    try:
        assert wait_until(lambda: monitor._obstruct_flag.is_set())
        router.handle_event.assert_not_called()
        assert monitor.check_motion() is True
        router.handle_event.assert_called_once_with("CAMERA_OBSTRUCTED")
        assert monitor.last_trigger_info.startswith("kontrast")
        assert monitor.check_motion() is False
    finally:
        monitor.stop_session()


def test_motion_trigger_records_change_percentage():
    monitor, _, _ = make()
    monitor.start_session("high")
    try:
        assert wait_until(lambda: monitor._motion_flag.is_set())
        assert monitor.last_trigger_info.startswith("değişim %")
    finally:
        monitor.stop_session()


def test_new_session_clears_trigger_info_and_obstruction():
    ticks = itertools.count()
    monitor, _, _ = make(
        camera=CoveredCamera(), clock=lambda: next(ticks) * 0.3
    )
    monitor.start_session("medium")
    try:
        assert wait_until(lambda: monitor._obstruct_flag.is_set())
        monitor.stop_session()
        monitor._open_camera = lambda: FakeCamera(still_reads=1000)
        monitor.start_session("medium")
        assert monitor.last_trigger_info is None
        assert not monitor._obstruct_flag.is_set()
    finally:
        monitor.stop_session()
