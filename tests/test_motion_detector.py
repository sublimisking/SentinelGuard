"""MotionDetector testleri: sentetik kareler, gercek kamera yok."""

import subprocess
import sys

import numpy as np

from sentinelguard.monitors.motion_detector import MotionDetector

W, H = 160, 120
BLOCK = 10


def _textured(seed: int = 0, h: int = H, w: int = W, block: int = BLOCK) -> np.ndarray:
    """Bloklu, yuksek kontrastli sahne (bulaniklastirmadan sonra da dokulu kalir)."""
    rng = np.random.default_rng(seed)
    small = rng.integers(0, 256, size=(-(-h // block), -(-w // block)), dtype=np.uint8)
    gray = np.kron(small, np.ones((block, block), dtype=np.uint8))[:h, :w]
    return np.dstack([gray, gray, gray])


def _moved(frame: np.ndarray, rows: int = 60) -> np.ndarray:
    """Kaldirma benzeri geometrik kayma: sahne dikeyde kayar."""
    return np.roll(frame, rows, axis=0)


def _replace_rows(frame: np.ndarray, fraction: float) -> np.ndarray:
    """Ust satirlarin icerigi degisir (isikla aciklanamaz: her piksel 128 kayar)."""
    out = frame.astype(np.int16)
    rows = int(round(frame.shape[0] * fraction))
    out[:rows] = (out[:rows] + 128) % 256
    return out.astype(np.uint8)


def _light(frame: np.ndarray, gain: float = 1.0, offset: float = 0.0) -> np.ndarray:
    """Genel isik/pozlama degisimi: kazanc + kayma, 0-255 kirpilir."""
    out = frame.astype(np.float32) * gain + offset
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def _ready(sensitivity: str = "medium") -> tuple[MotionDetector, np.ndarray]:
    """Ayrilma suresi bitmis, referansi alinmis detector dondurur."""
    det = MotionDetector(required_frames=3, sensitivity=sensitivity)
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
    det = MotionDetector(required_frames=3)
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
    moved = _moved(base)
    assert det.update(moved, 11.0) is False
    assert det.update(moved, 12.0) is False
    assert det.update(moved, 13.0) is True


def test_two_changed_frames_then_normal_does_not_trigger():
    det, base = _ready()
    moved = _moved(base)
    assert det.update(moved, 11.0) is False
    assert det.update(moved, 12.0) is False
    assert det.update(base, 13.0) is False
    assert det.update(moved, 14.0) is False
    assert det.update(moved, 15.0) is False


def test_single_frame_flash_does_not_trigger():
    det, base = _ready()
    # Tek karelik sahne bozulmasi ve tek karelik beyaz patlama (flas)
    assert det.update(_moved(base), 11.0) is False
    assert det.update(np.full_like(base, 255), 12.0) is False
    assert det.update(_light(base, 1.0, 100), 13.0) is False
    for i in range(5):
        assert det.update(base, 14.0 + i) is False


def test_gradual_geometric_change_against_reference_triggers_eventually():
    det, base = _ready()
    triggered = False
    for i in range(1, 60):
        # Yavas kaldirma: sahne her karede biraz daha kayar
        frame = _moved(base, min(3 * i, 60))
        if det.update(frame, 10.0 + i):
            triggered = True
            break
    assert triggered


def test_global_brightness_step_does_not_trigger():
    for change in ((1.0, 60), (1.0, -60), (1.6, 0), (0.5, 0), (2.0, 20)):
        det, base = _ready("high")
        lit = _light(base, *change)
        for i in range(20):
            assert det.update(lit, 11.0 + i) is False, change
        assert det.last_ratio < 0.15, change


def test_lights_off_then_auto_exposure_recovery_does_not_trigger():
    det, base = _ready("high")
    rng = np.random.default_rng(0)
    # Isik sondu (tam karanlik), sonra pozlama yavas yavas toparlaniyor,
    # hatta bir an fazla parlak cikiyor.
    gains = [0.0] * 3 + [0.03, 0.08, 0.15, 0.3, 0.5, 0.7, 0.9, 1.3, 1.15, 1.0]
    t = 11.0
    for gain in gains:
        for _ in range(3):
            noise = rng.integers(-3, 4, size=base.shape)
            frame = np.clip(
                _light(base, gain).astype(np.int16) + noise, 0, 255
            ).astype(np.uint8)
            assert det.update(frame, t) is False, gain
            t += 1.0
    assert det.last_ratio < 0.15


def test_lift_like_geometric_shift_triggers_at_medium_after_lighting_change():
    det, base = _ready("medium")
    # Isik degisti, alarm yok; ardindan PC kaldirildi
    lit = _light(base, 1.0, 40)
    for i in range(5):
        assert det.update(lit, 11.0 + i) is False
    moved = _moved(lit)
    results = [det.update(moved, 20.0 + i) for i in range(3)]
    assert det.last_ratio >= 0.7
    assert results == [False, False, True]


def test_person_sized_local_change_does_not_trigger():
    det, base = _ready()
    changed = _replace_rows(base, 0.20)
    for i in range(10):
        assert det.update(changed, 11.0 + i) is False
    assert 0.1 < det.last_ratio < 0.4


def test_partial_occlusion_does_not_freeze_reference_while_light_drifts():
    det, base = _ready()
    xs = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :, None]
    frame = base
    t = 11.0
    # Yandaki masada oturan biri karenin %20'sini kapatiyor; bu sirada gun
    # isigi yavasca ve esit olmayan bicimde (pencere tarafi daha cok) degisiyor.
    for i in range(400):
        drift = min(0.4 * i, 120.0) * xs
        lit = np.clip(base.astype(np.float32) + drift, 0, 255).astype(np.uint8)
        frame = _replace_rows(lit, 0.20)
        assert det.update(frame, t) is False, i
        t += 1.0
    assert det.last_ratio < 0.4
    # Gercek kaldirma hala yakalanir
    moved = _moved(frame)
    results = [det.update(moved, t + i) for i in range(3)]
    assert results == [False, False, True]


def test_sensitivity_high_triggers_at_38_percent_change_medium_does_not():
    base = _textured()
    changed = _replace_rows(base, 0.38)

    high, _ = _ready("high")
    results = [high.update(changed, 11.0 + i) for i in range(3)]
    assert results == [False, False, True]

    for level in ("medium", "low"):
        det, _ = _ready(level)
        for i in range(10):
            assert det.update(changed, 11.0 + i) is False


def test_triggers_only_once_until_reset():
    det, base = _ready()
    moved = _moved(base)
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
    changed = _replace_rows(base, 0.5)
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
    big_a = _textured(3, 240, 320, 20)
    # Boyut degisti, icerik cok farkli: alarm yok, kare yeni referans olur
    assert det.update(big_a, 11.0) is False
    assert det.last_ratio == 0.0
    for i in range(5):
        assert det.update(big_a, 12.0 + i) is False
        assert det.last_ratio < 0.01
    # Ayni boyutlu farkli kare yeni referansa gore karsilastirilir
    big_b = _moved(big_a, 120)
    results = [det.update(big_b, 20.0 + i) for i in range(3)]
    assert det.last_ratio > 0.7
    assert results == [False, False, True]


def test_module_imports_without_cv2():
    # Bozuk cv2 kurulumu uygulama acilisini cokertmemeli
    code = (
        "import sys; sys.modules['cv2'] = None; sys.modules['numpy'] = None\n"
        "import sentinelguard.monitors.motion_detector as md\n"
        "import sentinelguard.monitors.motion_monitor\n"
        "md.MotionDetector('high')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr


# --- Yeni varsayilanlar ve "kamera kapatildi" algilama ---


def test_default_needs_two_consecutive_frames():
    det = MotionDetector()
    det.reset(0.0)
    base = _textured()
    assert det.update(base, 10.0) is False
    moved = _moved(base)
    assert det.update(moved, 10.1) is False
    assert det.update(moved, 10.2) is True


def _blank(value: int) -> np.ndarray:
    return np.full((H, W, 3), value, dtype=np.uint8)


def test_blank_frames_for_half_a_second_flag_obstruction():
    for value in (0, 5, 128, 255):
        det, _ = _ready()
        det.update(_blank(value), 11.0)
        assert det.obstructed is False
        det.update(_blank(value), 11.6)
        assert det.obstructed is True


def test_blank_frame_shorter_than_half_a_second_does_not_flag():
    det, base = _ready()
    det.update(_blank(0), 11.0)
    det.update(_blank(0), 11.3)
    det.update(base, 11.4)
    det.update(_blank(0), 11.5)
    det.update(_blank(0), 11.9)
    assert det.obstructed is False


def test_dim_but_structured_scene_is_not_obstruction():
    det, base = _ready()
    dim = _light(base, gain=0.3)
    det.update(dim, 11.0)
    det.update(dim, 12.0)
    assert det.obstructed is False


def test_blank_frame_never_becomes_reference():
    det = MotionDetector(required_frames=3)
    det.reset(0.0)
    det.update(_blank(0), 10.0)
    det.update(_blank(0), 11.0)
    assert det.obstructed is False  # referans yokken kapatma sayilmaz
    base = _textured()
    det.update(base, 12.0)  # ilk iyi kare referans olur
    det.update(_blank(0), 12.1)
    det.update(_blank(0), 12.7)
    assert det.obstructed is True


def test_reset_clears_obstruction():
    det, _ = _ready()
    det.update(_blank(0), 11.0)
    det.update(_blank(0), 12.0)
    assert det.obstructed is True
    det.reset(20.0)
    assert det.obstructed is False
