"""Kaldirma alarmi icin kamera thread'i.

Thread kamerayi kendisi acar (yavas acilis UI'yi bloklamasin), Tk'ye
dokunmaz ve event_router'i cagirmaz. Olayi yalnizca ana thread'in
cagirdigi check_motion() gonderir.
"""

from __future__ import annotations

import threading
import time

from sentinelguard.monitors.motion_detector import MotionDetector

READ_FAIL_SECONDS = 3.0
STOP_JOIN_SECONDS = 2.0
READ_ERROR_MESSAGE = "Kamera görüntüsü alınamıyor."


def _default_open_camera():
    import cv2

    from sentinelguard.core.camera_capture import open_camera

    return open_camera(cv2)


class MotionMonitor:
    def __init__(
        self,
        event_router,
        open_camera=None,
        frame_interval: float = 0.2,
        clock=time.monotonic,
        settle_seconds: float = 10.0,
        join_timeout: float = STOP_JOIN_SECONDS,
    ) -> None:
        self.event_router = event_router
        self._open_camera = open_camera or _default_open_camera
        self._frame_interval = frame_interval
        self._clock = clock
        self._settle_seconds = settle_seconds
        self._join_timeout = join_timeout

        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._motion_flag = threading.Event()
        self._event_sent = False
        self._latest = None
        self._error: str | None = None

    @property
    def running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    # --- Disariya acik ---

    def start_session(self, sensitivity: str = "medium") -> None:
        self.stop_session()
        with self._lock:
            self._motion_flag.clear()
            self._event_sent = False
            self._latest = None
            self._error = None
        self._stop_event = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            args=(sensitivity, self._stop_event),
            daemon=True,
            name="SentinelGuardMotion",
        )
        self._thread.start()

    def stop_session(self) -> None:
        thread = self._thread
        self._stop_event.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(self._join_timeout)
        self._thread = None

    def check_motion(self) -> bool:
        """Ana thread cagirir; alarm bir oturumda bir kez iletilir."""
        if not self._motion_flag.is_set() or self._event_sent:
            return False
        self._event_sent = True
        self.event_router.handle_event("MOTION_DETECTED")
        return True

    def latest_frame(self):
        with self._lock:
            frame = self._latest
        return None if frame is None else frame.copy()

    def take_error(self) -> str | None:
        with self._lock:
            error, self._error = self._error, None
        return error

    # --- Ic ayrintilar ---

    def _set_error(self, message: str, stop: threading.Event) -> None:
        # Eski oturumun thread'i yeni oturumun durumuna yazmasin
        with self._lock:
            if not stop.is_set():
                self._error = message

    def _run(self, sensitivity: str, stop: threading.Event) -> None:
        try:
            camera = self._open_camera()
        except Exception as error:
            self._set_error(str(error) or "Kamera açılamadı.", stop)
            return
        try:
            if stop.is_set():
                return
            detector = MotionDetector(
                sensitivity, settle_seconds=self._settle_seconds
            )
            detector.reset(self._clock())
            fail_since = None
            error_reported = False
            while not stop.is_set():
                try:
                    ok, frame = camera.read()
                except Exception:
                    ok, frame = False, None
                now = self._clock()
                if ok and frame is not None:
                    fail_since = None
                    error_reported = False
                    with self._lock:
                        if not stop.is_set():
                            self._latest = frame.copy()
                    try:
                        if detector.update(frame, now):
                            with self._lock:
                                if not stop.is_set():
                                    self._motion_flag.set()
                    except Exception as error:
                        print(f"Hareket algılama hatası: {error}")
                else:
                    if fail_since is None:
                        fail_since = now
                    elif now - fail_since >= READ_FAIL_SECONDS and not error_reported:
                        error_reported = True
                        with self._lock:
                            if not stop.is_set():
                                # Alarm fotografi eski sahneyi gostermesin
                                self._latest = None
                        self._set_error(READ_ERROR_MESSAGE, stop)
                stop.wait(self._frame_interval)
        finally:
            try:
                camera.release()
            except Exception:
                pass
