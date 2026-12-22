"""Erkennung gegen frames/truth.json pruefen. Aufruf: python scripts/evaluate.py [proposal_dir]

Runden mit "darts": null sind unbeschriftet: die Erkennung wird als Vorschlag ausgegeben und (mit
proposal_dir) als annotierte Bilder abgelegt, damit man sie pruefen und in truth.json uebernehmen kann."""
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from openautoscore import config
from openautoscore.calib import score, to_board
from openautoscore.detect import fuse, tips_px

ROOT = Path(__file__).resolve().parent.parent
cfg = config.load()
CAMS = cfg.ids
out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if out_dir:
    out_dir.mkdir(parents=True, exist_ok=True)

truth = json.loads((ROOT / "frames/truth.json").read_text())
clip_dir = Path(truth["clip_dir"])
empty = cfg.load_empty()
H = cfg.calibrate_all(empty)

hits = total = 0
for rnd in truth["rounds"]:
    per_cam, frames = {}, {}
    for c in CAMS:
        cap = cv2.VideoCapture(str(clip_dir / truth["clips"][str(c)]))
        cap.set(cv2.CAP_PROP_POS_MSEC, rnd["frame_time_s"] * 1000)
        frames[c] = cap.read()[1]
        per_cam[c] = [to_board(H[c], t) for t in tips_px(frames[c], empty[c])]
    got = [(p, score(p)) for p, n in fuse(per_cam) if n >= 1.5][:3]  # hoechstens 3 Darts pro Aufnahme
    names = [s for _, s in got]
    want = rnd["darts"]
    if want is None:
        print(f"Runde {rnd['round']} (unbeschriftet): Vorschlag {sorted(names)}")
        if out_dir:
            Hi = {c: np.linalg.inv(H[c]) for c in CAMS}
            row = []
            for c in CAMS:
                im = frames[c].copy()
                for p, s in got:
                    q = cv2.perspectiveTransform(np.float32([[p]]), Hi[c])[0, 0]
                    cv2.circle(im, (int(q[0]), int(q[1])), 7, (0, 0, 255), 2)
                    cv2.putText(im, s, (int(q[0]) + 9, int(q[1])), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
                row.append(im)
            cv2.imwrite(str(out_dir / f"round{rnd['round']:02d}.jpg"), np.hstack([cv2.resize(r, (960, 540)) for r in row]))
        continue
    ok = Counter(names) & Counter(want)
    hits += sum(ok.values())
    total += len(want)
    print(f"Runde {rnd['round']}: wahr {sorted(want)}  erkannt {sorted(names)}  Treffer {sum(ok.values())}/{len(want)}")
print(f"Gesamt (beschriftet): {hits}/{total} Darts korrekt (Segment+Ring)")
