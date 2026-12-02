"""Kaldirma/kapatma alarmi icin olcum araci (uygulamanin parcasi degildir).

Gercek kamerayi acar, uygulamadakiyle ayni algilayiciyi calistirir ve her
saniye parlaklik, kontrast ve degisim oranini yazdirir. Siren calmaz.

Kullanim (proje klasorunden):
    .venv\\Scripts\\python tools\\camera_probe.py --seconds 60 --sensitivity medium

Denemeler (araci baslattiktan ~4 sn sonra referans alinir):
  1. Hicbir sey yapma 5 sn            -> "sakin" degerleri
  2. PC'yi kaldir ve geri koy         -> degisim oranini ve gecikmeyi gosterir
  3. Parmakla lensi kapat 2 sn, ac    -> kontrast / parlaklik degerleri
  4. Lamba ac/kapat (varsa)           -> isik degisiminde oran
Bitince (Ctrl+C ya da sure dolunca) ozet yazdirilir; cikti bana yapistirilabilir.
"""

from __future__ import annotations

import argparse
import time

from sentinelguard.core.motion_settings import SENSITIVITY_THRESHOLDS
from sentinelguard.monitors.motion_detector import (
    OBSTRUCT_MEAN,
    OBSTRUCT_STD,
    MotionDetector,
)

SETTLE_SECONDS = 3.0
CHANGE_START_RATIO = 0.20  # "degisim basladi" sayilan oran (gecikme olcumu icin)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument(
        "--sensitivity", choices=sorted(SENSITIVITY_THRESHOLDS), default="medium"
    )
    parser.add_argument(
        "--interval", type=float, default=0.1,
        help="algilama araligi (sn); uygulamadaki varsayilan 0.1",
    )
    args = parser.parse_args()

    import cv2

    from sentinelguard.core.camera_capture import open_camera

    try:
        camera = open_camera(cv2)
    except Exception as error:
        print(f"Kamera acilamadi: {error}")
        return

    detector = MotionDetector(args.sensitivity, settle_seconds=SETTLE_SECONDS)
    start = time.monotonic()
    detector.reset(start)
    threshold = SENSITIVITY_THRESHOLDS[args.sensitivity]
    print(
        f"Hassasiyet: {args.sensitivity} (esik %{threshold * 100:.0f}); "
        f"kapatma esikleri: kontrast<{OBSTRUCT_STD:g} veya parlaklik<{OBSTRUCT_MEAN:g}"
    )
    print(f"{SETTLE_SECONDS:g} sn sonra referans alinir. Ctrl+C ile bitir.\n")

    reads = 0
    processed = 0
    last_processed = None
    last_print = start
    max_ratio = 0.0
    min_std = 255.0
    min_mean = 255.0
    first_change = None
    motion_at = None
    obstruct_at = None
    blank_start = None
    first_blank_to_flag = None

    try:
        while True:
            now = time.monotonic()
            if now - start >= args.seconds:
                break
            ok, frame = camera.read()
            if not ok or frame is None:
                time.sleep(0.05)
                continue
            reads += 1
            now = time.monotonic()
            if last_processed is not None and now - last_processed < args.interval:
                continue
            last_processed = now
            processed += 1

            moved = detector.update(frame, now)
            t = now - start
            if t >= SETTLE_SECONDS:
                max_ratio = max(max_ratio, detector.last_ratio)
                min_std = min(min_std, detector.last_std)
                min_mean = min(min_mean, detector.last_mean)
                if first_change is None and detector.last_ratio >= CHANGE_START_RATIO:
                    first_change = now
                blank = (
                    detector.last_std < OBSTRUCT_STD
                    or detector.last_mean < OBSTRUCT_MEAN
                )
                if blank and blank_start is None:
                    blank_start = now
                if not blank:
                    blank_start = None
            if moved and motion_at is None:
                motion_at = now
                print(f"[{t:6.2f}s] >>> KALDIRMA ALARMI (oran %{detector.last_ratio * 100:.0f})")
            if detector.obstructed and obstruct_at is None:
                obstruct_at = now
                if blank_start is not None:
                    first_blank_to_flag = now - blank_start
                print(
                    f"[{t:6.2f}s] >>> KAMERA KAPATILDI ALARMI "
                    f"(kontrast {detector.last_std:.0f}, parlaklik {detector.last_mean:.0f})"
                )

            if now - last_print >= 0.5:
                last_print = now
                fps = reads / max(t, 1e-6)
                print(
                    f"[{t:6.2f}s] okuma {fps:4.1f}/sn  parlaklik {detector.last_mean:5.1f}  "
                    f"kontrast {detector.last_std:5.1f}  degisim %{detector.last_ratio * 100:3.0f}"
                )
    except KeyboardInterrupt:
        pass
    finally:
        camera.release()

    total = max(time.monotonic() - start, 1e-6)
    print("\n=== OZET ===")
    print(f"Kamera okuma hizi: {reads / total:.1f} kare/sn, algilama: {processed / total:.1f}/sn")
    print(f"En yuksek degisim: %{max_ratio * 100:.0f} (esik %{threshold * 100:.0f})")
    print(f"En dusuk kontrast: {min_std:.1f}, en dusuk parlaklik: {min_mean:.1f}")
    if first_change is not None and motion_at is not None:
        print(
            "Kaldirma gecikmesi (degisim %20'yi gecince -> alarm): "
            f"{(motion_at - first_change) * 1000:.0f} ms"
        )
    elif first_change is not None:
        print("Degisim oldu ama kaldirma alarmi tetiklenmedi (esik asilmadi).")
    if obstruct_at is not None and first_blank_to_flag is not None:
        print(f"Kapatma gecikmesi (duz kare -> alarm): {first_blank_to_flag * 1000:.0f} ms")
    elif min_std < OBSTRUCT_STD or min_mean < OBSTRUCT_MEAN:
        print("Kare duzlesti ama kapatma alarmi tetiklenmedi (sure yetmedi).")


if __name__ == "__main__":
    main()
