#!/usr/bin/env python3
"""Kameras einrichten und die Kalibrierung pruefen.

  python scripts/setup_cameras.py                      Kalibrierung aus den vorhandenen Referenzbildern pruefen,
                                                       Overlays nach calibration_check/ schreiben
  python scripts/setup_cameras.py --capture [--force]  vorher von den Kameras (config.toml: device) je ein Bild des
                                                       LEEREN Boards als Referenz aufnehmen (ueberschreibt nur mit --force)
  python scripts/setup_cameras.py --list               Kameras/Geraete anzeigen

Ablauf am Dart-PC: Board leer machen, --capture, dann Overlays ansehen. Stimmen Ringe und Zahlen nicht, ist label20
in config.toml (Bildposition der aufgedruckten 20) falsch; stimmt das Bild nicht, Kamera/Licht/Fokus pruefen."""
import sys
from pathlib import Path

import cv2

from openautoscore import calib, config
from openautoscore.calib import calibrate, draw_overlay

cfg = config.load()
out_dir = Path("calibration_check")

if "--list" in sys.argv:
    for c in cfg.cameras.values():
        cap = config.open_camera(c.device)
        ok, f = cap.read() if cap.isOpened() else (False, None)
        if not ok:
            state = "NICHT lesbar (belegt oder nicht vorhanden)"
        elif f.shape[:2] != (config.HEIGHT, config.WIDTH):
            state = f"lesbar, aber {f.shape[1]}x{f.shape[0]} statt {config.WIDTH}x{config.HEIGHT}"
        else:
            state = f"lesbar ({config.WIDTH}x{config.HEIGHT})"
        print(f"cam{c.id} {c.name:<8} {c.device:<14} {state}")
        cap.release()
    sys.exit(0)

if "--capture" in sys.argv:
    cfg.empty_dir.mkdir(parents=True, exist_ok=True)
    existing = [cfg.empty_path(i) for i in cfg.ids if cfg.empty_path(i).exists()]
    if existing and "--force" not in sys.argv:
        sys.exit(f"Referenzbilder existieren schon ({', '.join(map(str, existing))}). Mit --force ueberschreiben.")
    for c in cfg.cameras.values():
        cap = config.open_camera(c.device)
        frame = None
        for _ in range(15):  # Belichtung einpendeln lassen, letztes Bild nehmen
            ok, f = cap.read()
            frame = f if ok else frame
        cap.release()
        if frame is None:
            sys.exit(f"{c.device} liefert kein Bild")
        cv2.imwrite(str(cfg.empty_path(c.id)), frame)
        print(f"cam{c.id} {c.name}: {cfg.empty_path(c.id)} gespeichert")

out_dir.mkdir(exist_ok=True)
empty = cfg.load_empty()
H = {}
for i, cam in cfg.cameras.items():
    try:
        H[i] = calibrate(empty[i], cam.label20)
    except Exception as e:  # noqa: BLE001 - jede Fehlerursache soll als Hinweis erscheinen
        print(f"cam{i} {cam.name}: FEHLER {e}")
if len(H) < len(cfg.cameras):
    sys.exit(1)
# wie im Dienst: Ringradien des Boards aus allen Kameras messen, dann jede Kamera an die Ringkanten anpassen
calib.BOARD.update(calib.measure_board(empty, H))
print("Board gemessen (mm, Norm in Klammern): " + ", ".join(
    f"{k} {v:.1f} ({calib.NOMINAL[k]:g})" for k, v in calib.BOARD.items()))
for i, cam in cfg.cameras.items():
    Hr = calib.refine(empty[i], H[i])
    _, errs, _ = calib.ring_edges(empty[i], Hr)
    path = out_dir / f"cam{i}_overlay.jpg"
    cv2.imwrite(str(path), draw_overlay(empty[i], Hr))
    print(f"cam{i} {cam.name}: Kalibrierung ok, Ringkanten im Mittel {errs.mean():+.1f} mm, Streuung {errs.std():.1f} mm "
          f"-> {path} (Ringe und Zahlen mit dem Bild vergleichen)")
