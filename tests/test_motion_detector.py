"""MotionDetector testleri: sentetik kareler, gercek kamera yok."""

import numpy as np

from sentinelguard.monitors.motion_detector import MotionDetector

W, H = 160, 120


def _textured(seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    gray = rng.integers(50, 150, size=(H, W), dtype=np.uint8)
    return np.dstack([gray, gray, gray])


def _brighten_rows(frame: np.ndarray, fraction: float, delta: int = 100) -> np.ndarray:
    out = frame.astype(np.int16)
    rows = int(round(H * fraction))
    out[:rows] += delta
    return np.clip(out, 0, 255).astype(np.uint8)


def _ready(sensitivity: str = "medium") -> tuple[MotionDetector, np.ndarray]:
    """Ayrilma suresi bitmis, referansi alinmis detector dondurur."""
    det = MotionDetector(sensitivity=sensitivity)
    det.reset(0.0)
    base = _textured()
    assert det.update(base, 10.0) is False
    return det, base


def test_static_scene_never_triggers():
    det, base = _ready()
    for i in range(50):
        assert det.update(base, 11.0 + i) is False
    assert det.last_ratio < 0.01


def test_frames_during_settle_period_are_ignored():
    det = MotionDetector()
    det.reset(100.0)
    other = _textured(1)
    base = _textured(0)
    for t in (100.0, 103.0, 109.9):
        assert det.update(other, t) is False
    # Ayrilma bitti: bu kare referans olur
    assert det.update(base, 110.0) is False
    for i in range(5):
        assert det.update(base, 111.0 + i) is False
    assert det.last_ratio < 0.01


def test_large_shift_for_three_consecutive_frames_triggers():
    det, base = _ready()
    moved = _brighten_rows(base, 1.0)
    assert det.update(moved, 11.0) is False
    assert det.update(moved, 12.0) is False
    assert det.update(moved, 13.0) is True


def test_two_changed_frames_then_normal_does_not_trigger():
    det, base = _ready()
    moved = _brighten_rows(base, 1.0)
    assert det.update(moved, 11.0) is False
    assert det.update(moved, 12.0) is False
    assert det.update(base, 13.0) is False
    assert det.update(moved, 14.0) is False
    assert det.update(moved, 15.0) is False


def test_single_frame_flash_does_not_trigger():
    det, base = _ready()
    flash = _brighten_rows(base, 1.0)
    assert det.update(flash, 11.0) is False
    for i in range(5):
        assert det.update(base, 12.0 + i) is False


def test_gradual_change_against_reference_triggers_eventually():
    det, base = _ready()
    triggered = False
    for i in range(1, 60):
        delta = min(8 * i, 100)
        frame = np.clip(base.astype(np.int16) + delta, 0, 255).astype(np.uint8)
        if det.update(frame, 10.0 + i):
            triggered = True
            break
    assert triggered


def test_person_sized_local_change_does_not_trigger():
    det, base = _ready()
    changed = _brighten_rows(base, 0.20)
    for i in range(10):
        assert det.update(changed, 11.0 + i) is False
    assert 0.1 < det.last_ratio < 0.4


def test_sensitivity_high_triggers_at_55_percent_change_medium_does_not():
    base = _textured()
    changed = _brighten_rows(base, 0.55)

    high, _ = _ready("high")
    results = [high.update(changed, 11.0 + i) for i in range(3)]
    assert results == [False, False, True]

    medium, _ = _ready("medium")
    for i in range(10):
        assert medium.update(changed, 11.0 + i) is False


def test_triggers_only_once_until_reset():
    det, base = _ready()
    moved = _brighten_rows(base, 1.0)
    results = [det.update(moved, 11.0 + i) for i in range(8)]
    assert results.count(True) == 1

    det.reset(100.0)
    assert det.update(base, 105.0) is False  # ayrilma suresi
    assert det.update(base, 110.0) is False  # yeni referans
    results = [det.update(moved, 111.0 + i) for i in range(3)]
    assert results == [False, False, True]


def test_threshold_is_inclusive(monkeypatch):
    from sentinelguard.monitors import motion_detector as md

    base = _textured()
    changed = _brighten_rows(base, 0.5)
    probe, _ = _ready("high")
    probe.update(changed, 11.0)
    exact = probe.last_ratio
    assert 0.4 < exact < 0.7

    # Esik tam olarak olculen orana esitlenir: ">=" ile tetiklenmeli
    monkeypatch.setitem(md.SENSITIVITY_THRESHOLDS, "exact", exact)
    det, _ = _ready("exact")
    results = [det.update(changed, 11.0 + i) for i in range(3)]
    assert det.last_ratio == exact
    assert results == [False, False, True]


def test_none_frame_does_not_crash():
    det, base = _ready()
    assert det.update(None, 11.0) is False
    assert det.update(base, 12.0) is False


def test_size_change_retakes_reference_without_alarm():
    det, base = _ready()
    big_a = np.random.default_rng(3).integers(0, 255, (240, 320, 3), dtype=np.uint8)
    # Boyut degisti, icerik cok farkli: alarm yok, kare yeni referans olur
    assert det.update(big_a, 11.0) is False
    assert det.last_ratio == 0.0
    for i in range(5):
        assert det.update(big_a, 12.0 + i) is False
        assert det.last_ratio < 0.01
    # Ayni boyutlu farkli kare yeni referansa gore karsilastirilir
    big_b = np.clip(big_a.astype(np.int16) + 100, 0, 255).astype(np.uint8)
    results = [det.update(big_b, 20.0 + i) for i in range(3)]
    assert det.last_ratio > 0.7
    assert results == [False, False, True]
