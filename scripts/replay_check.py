"""Zustandsautomat ueber die ganzen Simulator-Videos laufen lassen und gegen frames/truth.json pruefen.

Aufruf: python scripts/replay_check.py [-v]   (-v: komplette Ereignisfolge)"""
import json
import sys
from collections import Counter
from pathlib import Path

import cv2

from openautoscore import config
from openautoscore.tracker import Tracker

ROOT = Path(__file__).resolve().parent.parent
cfg = config.load()
CAMS = cfg.ids
STEP = 3  # jedes 3. Bild = 10 Hz
verbose = "-v" in sys.argv

truth = json.loads((ROOT / "frames/truth.json").read_text())
clip_dir = Path(truth["clip_dir"])
empty = cfg.load_empty()
H = cfg.calibrate_all(empty)
tracker = Tracker(empty, H)
caps = {c: cv2.VideoCapture(str(clip_dir / truth["clips"][str(c)])) for c in CAMS}

names = lambda st: ["MISS" if t["segment"]["name"].startswith("M") else t["segment"]["name"] for t in st["throws"]]
rounds, last, i, events = [], [], 0, []
while True:
    frames = {c: caps[c].read()[1] for c in CAMS}
    if any(f is None for f in frames.values()):
        break
    i += 1
    if i % STEP:
        continue
    for st in tracker.push(frames):
        t = i / 30
        events.append((t, st["status"], st["numThrows"], st["event"], names(st)))
        if verbose:
            print(f"{t:6.1f}s {st['status']:<20} n={st['numThrows']} {st['event']:<16} {names(st)}")
        if st["event"] == "Takeout finished":
            rounds.append(last)
        if st["numThrows"]:
            last = names(st)

print(f"{len(rounds)} Aufnahmen abgeschlossen (Wahrheit: {len(truth['rounds'])})")
hits = total = extra = 0
for rnd, got in zip(truth["rounds"], rounds):
    want = rnd["darts"]
    ok = Counter(got) & Counter(want)
    hits += sum(ok.values())
    total += len(want)
    extra += len(got) - sum(ok.values())
    print(f"Runde {rnd['round']}: wahr {sorted(want)}  erkannt {got}  Treffer {sum(ok.values())}/{len(want)}")
print(f"Gesamt: {hits}/{total} Darts korrekt, {extra} erkannte Darts ohne Gegenstueck")
