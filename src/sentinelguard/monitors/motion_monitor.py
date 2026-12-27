"""Kaldirma alarmi icin kamera thread'i.

Thread kamerayi kendisi acar (yavas acilis UI'yi bloklamasin), Tk'ye
dokunmaz ve event_router'i cagirmaz. Olayi yalnizca ana thread'in
cagirdigi check_motion() gonderir.
"""

from __future__ import annotations

import logging
import threading
import time

from sentinelguard.core.i18n import t_stored
from sentinelguard.monitors.motion_detector import MotionDetector

logger = logging.getLogger(__name__)

READ_FAIL_SECONDS = 3.0
STOP_JOIN_SECONDS = 2.0
READ_ERROR_MESSAGE = "Kamera görüntüsü alınamıyor."
# Kamera surekli okunur (tampondaki eski kareler birikmesin); algilama yalnizca
# frame_interval araliginda calisir. Bu, okumalar arasi en kisa bekleme.
MIN_READ_GAP = 0.002
# Tek bozuk kare sensoru kapatmaz; bu kadar ardisik hata kapatir.
MAX_CONSECUTIVE_FRAME_ERRORS = 5


def _default_open_camera():
    import cv2

    from sentinelguard.core.camera_capture import open_camera

    return open_camera(cv2)


class MotionMonitor:
    def __init__(
        self,
        event_router,
        open_camera=None,
        frame_interval: float = 0.1,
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
        self._obstruct_flag = threading.Event()
        self._event_sent = False
        self._obstruct_sent = False
        # Son alarmin nedeni (olay gecmisine yazilir), ornegin "degisim %72"
        self.last_trigger_info: str | None = None
        self._ready = False
        self._frame_errors = 0
        self._reset_requested = threading.Event()
        self._generation = 0
        self._latest = None
        self._error: str | None = None

    @property
    def is_ready(self) -> bool:
        with self._lock:
            return self._ready and not self._stop_event.is_set()

    @property
    def running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    # --- Disariya acik ---

    def start_session(self, sensitivity: str = "medium") -> None:
        self.stop_session()
        with self._lock:
            self._ready = False
            self._generation += 1
            self._reset_requested.clear()
            self._frame_errors = 0
            self._motion_flag.clear()
            self._obstruct_flag.clear()
            self._event_sent = False
            self._obstruct_sent = False
            self.last_trigger_info = None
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

    def reset_baseline(self) -> None:
        """Kamerayi yeniden baslatmadan referansi ve bekleyen bayraklari sifirlar."""
        with self._lock:
            self._ready = False
            self._generation += 1
            self._motion_flag.clear()
            self._obstruct_flag.clear()
            self.last_trigger_info = None
        self._reset_requested.set()

    def stop_session(self) -> None:
        thread = self._thread
        self._stop_event.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(self._join_timeout)
        self._thread = None

    def check_motion(self) -> bool:
        """Ana thread cagirir; her alarm turu bir oturumda bir kez iletilir."""
        sent = False
        if self._motion_flag.is_set() and not self._event_sent:
            self._event_sent = True
            self.event_router.handle_event("MOTION_DETECTED")
            sent = True
        if self._obstruct_flag.is_set() and not self._obstruct_sent:
            self._obstruct_sent = True
            self.event_router.handle_event("CAMERA_OBSTRUCTED")
            sent = True
        return sent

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

    def _process_frame(self, detector, frame, now, stop) -> None:
        try:
            generation = self._generation
            moved = detector.update(frame, now)
            with self._lock:
                if stop.is_set() or generation != self._generation:
                    return
                self._frame_errors = 0
                self._ready = detector.is_ready
                if moved:
                    self.last_trigger_info = (
                        t_stored("event.change", percent=f"{detector.last_ratio * 100:.0f}")
                    )
                    self._motion_flag.set()
                if detector.obstructed and not self._obstruct_flag.is_set():
                    self.last_trigger_info = (
                        t_stored(
                            "event.contrast",
                            contrast=f"{detector.last_std:.0f}",
                            brightness=f"{detector.last_mean:.0f}",
                        )
                    )
                    self._obstruct_flag.set()
        except Exception as error:
            logger.warning(f"Hareket algılama hatası: {error}", exc_info=error)
            with self._lock:
                # Eski oturumun thread'i yeni oturumun sayacini kirletmesin
                if stop.is_set():
                    return
                self._frame_errors += 1
                if self._frame_errors >= MAX_CONSECUTIVE_FRAME_ERRORS:
                    self._error = str(error)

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
            last_processed = None
            while not stop.is_set():
                try:
                    ok, frame = camera.read()
                except Exception:
                    ok, frame = False, None
                now = self._clock()
                if self._reset_requested.is_set():
                    self._reset_requested.clear()
                    detector.reset(now)
                    last_processed = None
                if ok and frame is not None:
                    fail_since = None
                    error_reported = False
                    with self._lock:
                        if not stop.is_set():
                            self._latest = frame.copy()
                    if (
                        last_processed is None
                        or now - last_processed >= self._frame_interval
                    ):
                        last_processed = now
                        self._process_frame(detector, frame, now, stop)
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
                stop.wait(MIN_READ_GAP if ok else self._frame_interval)
        except Exception as error:
            self._set_error(str(error), stop)
        finally:
            try:
                camera.release()
            except Exception:
                pass
