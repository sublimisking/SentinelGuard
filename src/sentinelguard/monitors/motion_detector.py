"""Kaldirma alarmi icin saf hareket algilama (kamera ve thread yok)."""

from __future__ import annotations

import cv2
import numpy as np

from sentinelguard.core.motion_settings import (
    DEFAULT_SENSITIVITY,
    SENSITIVITY_THRESHOLDS,
)

PROCESS_SIZE = (160, 120)
BLUR_KERNEL = (5, 5)
REFERENCE_UPDATE_RATIO = 0.10
REFERENCE_ALPHA = 0.05


class MotionDetector:
    def __init__(
        self,
        sensitivity: str = "medium",
        settle_seconds: float = 10.0,
        pixel_diff: int = 25,
        required_frames: int = 3,
    ) -> None:
        if sensitivity not in SENSITIVITY_THRESHOLDS:
            sensitivity = DEFAULT_SENSITIVITY
        self._threshold = SENSITIVITY_THRESHOLDS[sensitivity]
        self._settle_seconds = settle_seconds
        self._pixel_diff = pixel_diff
        self._required_frames = required_frames
        self.last_ratio = 0.0
        self.reset(0.0)

    def reset(self, now: float) -> None:
        """Ayrilma suresini now'dan baslatir, referansi siler, tetigi acar."""
        self._settle_until = now + self._settle_seconds
        self._reference: np.ndarray | None = None
        self._raw_shape: tuple | None = None
        self._consecutive = 0
        self._triggered = False
        self.last_ratio = 0.0

    @staticmethod
    def _process(frame: np.ndarray) -> np.ndarray:
        small = cv2.resize(frame, PROCESS_SIZE, interpolation=cv2.INTER_AREA)
        if small.ndim == 3:
            small = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(small, BLUR_KERNEL, 0)

    def update(self, frame: np.ndarray | None, now: float) -> bool:
        if frame is None or now < self._settle_until:
            return False
        try:
            current = self._process(frame)
        except cv2.error:
            # Bozuk kare: sessizce atla
            return False

        if self._reference is None or self._raw_shape != frame.shape:
            # Ilk kare ya da boyut degisti: referans yeniden alinir
            self._raw_shape = frame.shape
            self._reference = current.astype(np.float32)
            self._consecutive = 0
            self.last_ratio = 0.0
            return False

        diff = np.abs(current.astype(np.float32) - self._reference)
        ratio = float(np.count_nonzero(diff > self._pixel_diff)) / diff.size
        self.last_ratio = ratio

        if ratio < REFERENCE_UPDATE_RATIO:
            # Yavas isik degisimlerine uyum; ani degisimde referans korunur
            cv2.accumulateWeighted(
                current.astype(np.float32), self._reference, REFERENCE_ALPHA
            )

        if ratio >= self._threshold:
            self._consecutive += 1
        else:
            self._consecutive = 0

        if self._consecutive >= self._required_frames and not self._triggered:
            self._triggered = True
            return True
        return False
