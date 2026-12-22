"""Offline-Testbank: die Erkennung mit dem aktuellen Code gegen alle gesammelten, korrigierten Darts pruefen.

  python scripts/offline_eval.py [--cases frames/live/cases.jsonl] [--debug-dir frames/live/debug]
                                 [--split match|none] [--save NAME] [--compare NAME]

Eingabe: die mit `scripts/corrections.py --export` gesicherten Faelle (Wahrheit aus dem Frontend von scoreboard)
und die Debug-Bilder (links vorher, rechts nachher) je Kamera. Je Dart wird wie im Dienst gerechnet: Spitze
(`new_dart_tip`), Dartachse (`dart_axis`), Fusion (`Tracker._fuse`). Ausgabe je Datensatz: richtig jetzt gegen
richtig damals (live gemeldet), dazu die Darts, die gegenueber damals kippen.

Aeltere Bilder (vor dem 04.10., 14:11) tragen eine eingezeichnete Markierung an der Spitze: dort wird die damals
gemessene Spitze genommen und nur die Achse neu bestimmt. Aenderungen an der Spitzensuche selbst zeigen sich
also nur an den neueren Bildern (Spalte "neu").

Grenzen: misst nur Lage der Spitze und Fusion fuer Darts, die live erkannt wurden. Zeitverhalten (Takeout,
Fehlausloesung, Phantom-Darts) und nicht erkannte Darts prueft das nicht (dafuer replay_check.py und Live-Spiele).
Regel (CLAUDE.md): eine Aenderung gilt nur, wenn sie in mehreren Datensaetzen besser ist, nicht nur in einem."""
import argparse
import json
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

from openautoscore import calib, config
from openautoscore.calib import R_BOARD, segment_info, to_board
from openautoscore.detect import dart_axis, new_dart_tip, tip_direction
from openautoscore.tracker import Tracker

H = Hi0 = None  # je Prozess gesetzt (_init): aktuelle Kalibrierung und die Block-Kalibrierung von damals


def norm(name):
    return "Miss" if name == "0" or name.startswith("M") else name


def name_of(p):
    return norm(segment_info(p)[1]["name"])


def _init(mode):
    global H, Hi0
    cfg = config.load()
    H0 = cfg.calibrate_all(refined=False)  # damit wurden die alten Spitzen ins Journal geschrieben
    Hi0 = {c: np.linalg.inv(h) for c, h in H0.items()}
    if mode == "nominal":
        H = H0
    elif mode == "board":  # gemessene Ringradien, Kameras wie bisher
        calib.BOARD.update(calib.measure_board(cfg.load_empty(), H0))
        H = H0
    else:  # wie der Dienst: Radien messen und Kameras an die Ringkanten anpassen
        H = cfg.calibrate_all()


def _load(debug_dir, obs):
    img = cv2.imread(str(Path(debug_dir) / obs["image"])) if obs.get("image") else None
    if img is None:
        return None, None
    w = img.shape[1] // 2
    pre, post = img[:, :w], img[:, w:].copy()
    if "tip_px" not in obs:  # aeltere Bilder: Spitze war magentafarben eingezeichnet -> durch das Vorher-Bild ersetzen
        b, g, r = cv2.split(post.astype(int))
        mag = cv2.dilate(((b > 170) & (r > 170) & (g < 120)).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        post[mag] = pre[mag]
    return pre, post


def evaluate(args):
    """Ein Dart: mit dem aktuellen Code neu rechnen. Liefert (Feld jetzt, je Kamera Feld) oder None."""
    case, debug_dir = args
    d = {"pts": [], "lines": [], "line_pts": []}
    per_cam = {}
    for o in case["obs"]:
        pre, post = _load(debug_dir, o)
        if pre is None:
            continue
        if "tip_px" in o:
            tip = new_dart_tip(post, pre, tdir=tip_direction(H[o["cam"]]))
            if tip is None:
                continue
            p = to_board(H[o["cam"]], tip)
        else:  # aeltere Bilder: die Markierung verdeckt die Spitze, damals gemessene Spitze nehmen
            p0 = np.array([o["coords"]["x"] * R_BOARD, -o["coords"]["y"] * R_BOARD])
            tip = cv2.perspectiveTransform(np.float32([[p0]]), Hi0[o["cam"]])[0, 0]
            p = to_board(H[o["cam"]], tip)
        d["pts"].append(p)
        per_cam[o["cam"]] = name_of(p)
        line = dart_axis(post, pre, tip, H[o["cam"]], tdir=tip_direction(H[o["cam"]]))
        if line is not None:
            d["lines"].append(line)
            d["line_pts"].append(p)
    if not d["pts"]:
        return None
    return name_of(Tracker._fuse(d)), per_cam


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="frames/live/cases.jsonl")
    ap.add_argument("--debug-dir", default="frames/live/debug")
    ap.add_argument("--split", choices=("match", "none"), default="match", help="Datensaetze: je Match oder alles")
    ap.add_argument("--calib", choices=("refined", "board", "nominal"), default="refined",
                    help="refined = wie der Dienst; board = nur gemessene Ringradien; nominal = Normmasse (bis 04.10.)")
    ap.add_argument("--save", default=None, help="Ergebnis je Dart unter frames/live/eval_NAME.json ablegen")
    ap.add_argument("--compare", default=None, help="mit einem gespeicherten Lauf vergleichen")
    args = ap.parse_args()

    cases = [json.loads(line) for line in Path(args.cases).read_text().splitlines() if line.strip()]
    with Pool(initializer=_init, initargs=(args.calib,)) as pool:
        results = pool.map(evaluate, [(c, args.debug_dir) for c in cases], chunksize=4)

    groups = defaultdict(lambda: {"n": 0, "then": 0, "now": 0})
    cams = defaultdict(lambda: [0, 0])
    flips, run = [], {}
    for c, res in zip(cases, results):
        key = c["visit"].split(" Leg")[0] if args.split == "match" else "alle"
        truth = norm(c["truth"])
        now = res[0] if res else norm(c["reported"])  # nicht neu rechenbar: damaliges Ergebnis zaehlt
        then = norm(c["reported"])
        for g in (key, "gesamt"):
            groups[g]["n"] += 1
            groups[g]["then"] += then == truth
            groups[g]["now"] += now == truth
        if res:
            for cam, seen in res[1].items():
                cams[cam][0] += seen == truth
                cams[cam][1] += 1
        dart_id = f"{c['time']} {c['visit']} Dart {c['dart']}"
        run[dart_id] = now
        if (now == truth) != (then == truth):
            imgs = " ".join(o["image"] for o in c["obs"] if o.get("image"))
            flips.append(f"  {'+' if now == truth else '-'} {dart_id}: wahr {truth}, damals {then}, jetzt {now}  {imgs}")

    print(f"{'Datensatz':<12} {'Darts':>5} {'damals':>8} {'jetzt':>8}")
    for g in sorted(groups, key=lambda k: (k == "gesamt", k)):
        s = groups[g]
        print(f"{g:<12} {s['n']:>5} {s['then']:>8} {s['now']:>8}  ({s['now'] - s['then']:+d})")
    print("\nJe Kamera (Feld richtig, Spitze allein):")
    for cam in sorted(cams):
        ok, n = cams[cam]
        print(f"  cam{cam}: {ok}/{n} ({ok / n:.0%})")
    print(f"\nGegenueber damals gekippt (+ jetzt richtig, - jetzt falsch): {len(flips)}")
    print("\n".join(flips))

    if args.compare:
        old = json.loads(Path(f"frames/live/eval_{args.compare}.json").read_text())
        truth = {f"{c['time']} {c['visit']} Dart {c['dart']}": norm(c["truth"]) for c in cases}
        diff = [k for k in run if k in old and old[k] != run[k]]
        print(f"\nGegenueber Lauf '{args.compare}': {len(diff)} Darts anders")
        for k in diff:
            mark = "+" if run[k] == truth[k] else "-" if old[k] == truth[k] else " "
            print(f"  {mark} {k}: wahr {truth[k]}, vorher {old[k]}, jetzt {run[k]}")
    if args.save:
        Path(f"frames/live/eval_{args.save}.json").write_text(json.dumps(run, indent=0))
        print(f"\nGespeichert als frames/live/eval_{args.save}.json")


if __name__ == "__main__":
    main()
