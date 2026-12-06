"""Kaldirma alarmi icin saf hareket algilama (kamera ve thread yok).

cv2/numpy yalnizca kare islenirken yuklenir: bozuk bir cv2 kurulumu
uygulamanin acilisini cokertmez, yalnizca kaldirma alarmi calismaz.

Isik normallestirme: ani isik degisimi (lamba acilip kapanmasi, otomatik
pozlama sicramasi) pikselleri genel olarak "kazanc * eski + kayma" seklinde
degistirir. Fark alinmadan once referans bu dogrusal modelle mevcut kareye
uydurulur (aykiri pikselleri disarida birakan saglam uydurma). Boylece genel
parlaklik degisimi sifira yakin, sahnenin geometrik degisimi (kaldirma) ise
yuksek fark verir. pixel_diff (25) bu uydurmadan sonra kalan farktir; mevcut
karenin gri seviyesi biriminde olculur.
"""

from __future__ import annotations

from sentinelguard.core.motion_settings import (
    DEFAULT_SENSITIVITY,
    SENSITIVITY_THRESHOLDS,
)

PROCESS_SIZE = (160, 120)
BLUR_KERNEL = (5, 5)
REFERENCE_ALPHA = 0.05
# Doygun (tam siyah/beyaz) pikseller isik modeline uymaz, disarida kalir.
SATURATION_LOW = 2
SATURATION_HIGH = 253
# Kullanilabilir piksel bu orandan azsa kare bilgi tasimaz (karanlik/flas).
MIN_VALID_RATIO = 0.10
MAX_GAIN = 8.0
FIT_ITERATIONS = 8
# Kamera kapatildi (lens orutuldu / kapak kapandi) algilama: kare neredeyse
# duz (kontrast dusuk) ya da cok karanlik ise "kapali" sayilir. Degerler gri
# seviyesi (0-255) birimindedir; gercek kamerayla tools/camera_probe.py ile
# ayarlanir. Kutuphane gibi iyi aydinlatilmis yerler icin tasarlandi.
OBSTRUCT_STD = 6.0
OBSTRUCT_MEAN = 20.0
OBSTRUCT_SECONDS = 0.5


def _refine_light(cur, ref, valid, gain, offset, band):
    """Bant icindeki piksellerle kazanc/kaymayi en kucuk karelerle iyilestirir."""
    import numpy as np

    min_count = MIN_VALID_RATIO * cur.size
    for _ in range(FIT_ITERATIONS):
        inliers = valid & (np.abs(cur - (gain * ref + offset)) <= band)
        if np.count_nonzero(inliers) < min_count:
            break
        r = ref[inliers]
        c = cur[inliers]
        r_mean = float(r.mean())
        c_mean = float(c.mean())
        variance = float(((r - r_mean) ** 2).mean())
        if variance > 1e-3:
            slope = float(((r - r_mean) * (c - c_mean)).mean()) / variance
            # Negatif kazanc isik degil (goruntu tersine donmez)
            gain = min(max(slope, 0.0), MAX_GAIN)
        offset = c_mean - gain * r_mean
    return gain, offset


def _changed_mask(cur, ref, valid, band):
    """Isik modeli cikarildiktan sonra band'i asan pikselleri dondurur.

    Iki baslangic denenir (kazanc 1 / medyan orani); sahneyi en iyi aciklayan,
    yani en az degisen piksel birakan isik modeli secilir.
    """
    import numpy as np

    cur_valid = cur[valid]
    ref_valid = ref[valid]
    starts = [(1.0, float(np.median(cur_valid - ref_valid)))]
    ratio_gain = (float(np.median(cur_valid)) + 1.0) / (
        float(np.median(ref_valid)) + 1.0
    )
    ratio_gain = min(ratio_gain, MAX_GAIN)
    starts.append(
        (ratio_gain, float(np.median(cur_valid - ratio_gain * ref_valid)))
    )

    best = None
    for gain, offset in starts:
        gain, offset = _refine_light(cur, ref, valid, gain, offset, band)
        predicted = np.clip(gain * ref + offset, 0.0, 255.0)
        changed = np.abs(cur - predicted) > band
        count = int(np.count_nonzero(changed))
        if best is None or count < best[0]:
            best = (count, changed)
    return best[1]


class MotionDetector:
    def __init__(
        self,
        sensitivity: str = "medium",
        settle_seconds: float = 10.0,
        pixel_diff: int = 25,
        required_frames: int = 2,
        obstruct_seconds: float = OBSTRUCT_SECONDS,
    ) -> None:
        if sensitivity not in SENSITIVITY_THRESHOLDS:
            sensitivity = DEFAULT_SENSITIVITY
        self._threshold = SENSITIVITY_THRESHOLDS[sensitivity]
        self._settle_seconds = settle_seconds
        self._pixel_diff = pixel_diff
        self._required_frames = required_frames
        self._obstruct_seconds = obstruct_seconds
        self.last_ratio = 0.0
        self.last_mean = 0.0
        self.last_std = 0.0
        self.reset(0.0)

    def reset(self, now: float) -> None:
        """Ayrilma suresini now'dan baslatir, referansi siler, tetigi acar."""
        self._settle_until = now + self._settle_seconds
        self._reference = None
        self._raw_shape: tuple | None = None
        self._consecutive = 0
        self._triggered = False
        self._blank_since: float | None = None
        # Kamera kapatildi algisi: kalici (reset'e kadar) ve ayri bir bayrak
        self.obstructed = False
        self.last_ratio = 0.0

    @property
    def is_ready(self):
        return self._reference is not None

    @staticmethod
    def _process(frame):
        import cv2
        import numpy as np

        small = cv2.resize(frame, PROCESS_SIZE, interpolation=cv2.INTER_AREA)
        if small.ndim == 3:
            small = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(small, BLUR_KERNEL, 0).astype(np.float32)

    def update(self, frame, now: float) -> bool:
        if frame is None or now < self._settle_until:
            return False
        import cv2
        import numpy as np

        try:
            current = self._process(frame)
        except cv2.error:
            # Bozuk kare: sessizce atla
            return False

        self.last_mean = float(current.mean())
        self.last_std = float(current.std())
        if self.last_std < OBSTRUCT_STD or self.last_mean < OBSTRUCT_MEAN:
            # Kare duz ya da cok karanlik: referans ASLA bu kareye gecmez.
            self._consecutive = 0
            self.last_ratio = 0.0
            if self._reference is not None:
                if self._blank_since is None:
                    self._blank_since = now
                elif (
                    now - self._blank_since >= self._obstruct_seconds
                    and not self.obstructed
                ):
                    self.obstructed = True
            return False
        self._blank_since = None

        if self._reference is None or self._raw_shape != frame.shape:
            # Ilk kare ya da boyut degisti: referans yeniden alinir
            self._raw_shape = frame.shape
            self._reference = current
            self._consecutive = 0
            self.last_ratio = 0.0
            return False

        valid = (current > SATURATION_LOW) & (current < SATURATION_HIGH)
        if np.count_nonzero(valid) < MIN_VALID_RATIO * current.size:
            # Tam karanlik ya da flas: karar verilemez, referans korunur
            self._consecutive = 0
            self.last_ratio = 0.0
            return False

        changed = _changed_mask(
            current, self._reference, valid, float(self._pixel_diff)
        )
        ratio = float(np.count_nonzero(changed)) / changed.size
        self.last_ratio = ratio

        # Yalnizca degismeyen pikseller referansa yavasca uyar: karenin bir
        # kismi uzun sure kapali kalsa da geri kalan isik degisimini izler.
        unchanged = np.logical_not(changed).astype(np.uint8)
        cv2.accumulateWeighted(
            current, self._reference, REFERENCE_ALPHA, mask=unchanged
        )

        if ratio >= self._threshold:
            self._consecutive += 1
        else:
            self._consecutive = 0

        if self._consecutive >= self._required_frames and not self._triggered:
            self._triggered = True
            return True
        return False
