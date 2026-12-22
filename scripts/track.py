"""Differenzielle Erkennung (Dart fuer Dart) gegen frames/truth.json. Aufruf: python scripts/track.py [-v]"""
import json
import sys
from collections import Counter
from pathlib import Path

import cv2

from openautoscore import config
from openautoscore.calib import score, to_board
from openautoscore.detect import medoid, new_dart_tip, tip_direction
from openautoscore.throws import dart_events

ROOT = Path(__file__).resolve().parent.parent
cfg = config.load()
CAMS = cfg.ids
FPS_STEP = 3  # jedes 3. Bild (10 Hz)
MERGE_FRAMES = 15  # Ereignisse verschiedener Kameras innerhalb 1,5 s = derselbe Dart
verbose = "-v" in sys.argv

truth = json.loads((ROOT / "frames/truth.json").read_text())
clip_dir = Path(truth["clip_dir"])
empty = cfg.load_empty()
H = cfg.calibrate_all(empty)


def read_window(c, t0, t1):
    cap = cv2.VideoCapture(str(clip_dir / truth["clips"][str(c)]))
    cap.set(cv2.CAP_PROP_POS_MSEC, t0 * 1000)
    frames = []
    for i in range(int((t1 - t0) * 30)):
        ok, f = cap.read()
        if not ok:
            break
        if i % FPS_STEP == 0:
            frames.append(f)
    return frames


hits = total = extra = 0
prev_takeout = None
for rnd in truth["rounds"]:
    t0 = 0.0 if prev_takeout is None else prev_takeout + 3.0
    t1 = rnd["takeout_start_s"] - 0.3
    prev_takeout = rnd["takeout_start_s"]
    frames = {c: read_window(c, t0, t1) for c in CAMS}
    n = min(len(v) for v in frames.values())
    # Ereignisse je Kamera (ein verdeckter Dart faellt evtl. nur einer Kamera auf), dann zeitlich zusammenfassen
    ev = sorted((post, c, pre) for c in CAMS for pre, post in dart_events(frames[c][:n], empty[c]))
    clusters = []
    for post, c, pre in ev:
        if clusters and post - clusters[-1][-1][0] <= MERGE_FRAMES and all(c != x[1] for x in clusters[-1]):
            clusters[-1].append((post, c, pre))
        else:
            clusters.append([(post, c, pre)])
    got = []
    for cl in clusters:
        pts = []
        for post, c, pre in cl:
            tip = new_dart_tip(frames[c][post], empty[c] if pre is None else frames[c][pre], tdir=tip_direction(H[c]))
            if tip is not None:
                pts.append(to_board(H[c], tip))
        if pts:
            got.append(score(medoid(pts)))
    want = rnd["darts"]
    ok = Counter(got) & Counter(want)
    hits += sum(ok.values())
    extra += len(got) - sum(ok.values())
    # extra = erkannte Darts ohne Gegenstueck in der Wahrheit (falsch positiv / falsch klassifiziert)
    total += len(want)
    print(f"Runde {rnd['round']}: wahr {sorted(want)}  erkannt {got}  Treffer {sum(ok.values())}/{len(want)}")
print(f"Gesamt: {hits}/{total} Darts korrekt (Segment+Ring), {extra} erkannte Darts ohne Gegenstueck")
