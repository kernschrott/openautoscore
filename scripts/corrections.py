"""Korrekturen aus scoreboard gegen die Erkennung von openautoscore abgleichen.

  python scripts/corrections.py --db <Kopie von scoreboard.db> --journal <journal.jsonl> [--debug-dir <dir>]
                                [--export frames/live_cases.jsonl]
  python scripts/corrections.py --corrections frames/live/corrections.jsonl --journal <journal.jsonl> ...
      (Debug-Modus im Frontend: Korrekturen sind den Darts ueber `ref` direkt zugeordnet, keine DB noetig)

Ablauf: openautoscore mit --journal (und gern --debug-dir) starten, in scoreboard spielen und falsche Wuerfe
im Frontend korrigieren. scoreboard schreibt am Ende jedes Legs die Aufnahmen in die DB; korrigierte Darts
erkennt man dort daran, dass das Segment nur name/multiplier hat (ein Miss heisst "0"). Dieses Skript ordnet die
Aufnahmen dem Journal zu und zeigt je Kamera, was sie gesehen hat.

Die DB wird nur lesend geoeffnet. Trotzdem eine Kopie benutzen (CLAUDE.md). Wahrheit: nicht korrigierte Darts gelten
als richtig erkannt, korrigierte als falsch. Das ist nur so gut wie die Sorgfalt beim Korrigieren."""
import argparse
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from openautoscore import calib, config
from openautoscore.calib import R_BOARD


def rings():
    """Radien in mm je Feld (Spitze muss dort liegen) nach dem aktuellen Board-Modell; Single = inneres oder
    aeusseres Feld."""
    b = calib.BOARD
    return {"DB": [(0, b["bull_in"])], "SB": [(b["bull_in"], b["bull_out"])],
            "S": [(b["bull_out"], b["triple_in"]), (b["triple_out"], b["double_in"])],
            "T": [(b["triple_in"], b["triple_out"])], "D": [(b["double_in"], b["double_out"])],
            "M": [(b["double_out"], math.inf)]}


def norm(name):
    """Segmentname vereinheitlichen: Miss heisst bei uns M<n>, in scoreboard "0"."""
    return "Miss" if name == "0" or name.startswith("M") else name


def ring_error(name, coords):
    """Radialer Fehler in mm: 0 im richtigen Ring, > 0 zu weit aussen, < 0 zu weit innen."""
    r = math.hypot(coords["x"], coords["y"]) * R_BOARD
    key = "M" if name == "Miss" else name if name in ("DB", "SB") else name[0]
    best = None
    for lo, hi in rings()[key]:
        e = 0.0 if lo <= r <= hi else (r - hi if r > hi else r - lo)
        best = e if best is None or abs(e) < abs(best) else best
    return best


def number(name):
    return None if name in ("Miss", "DB", "SB") else int(name[1:])


def load_visits(db, since_utc):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = con.execute(
        "select v.id, m.id, l.leg_number, v.visit_number, v.throws_json from visits v "
        "join legs l on l.id = v.leg_id join matches m on m.id = l.match_id "
        "where m.created_at >= ? order by v.id", (since_utc.strftime("%Y-%m-%d %H:%M:%S"),)).fetchall()
    con.close()
    out = []
    for vid, mid, leg, vnum, tj in rows:
        throws = [{"name": norm(t["segment"]["name"]), "corrected": "bed" not in t["segment"]} for t in json.loads(tj)]
        out.append({"id": vid, "label": f"Match {mid} Leg {leg} Aufnahme {vnum}", "throws": throws})
    return out


def match(visits, journal, window=4):
    """Aufnahmen der DB den Journalzeilen zuordnen (gleiche Reihenfolge; nicht korrigierte Darts muessen passen)."""
    pairs, j = [], 0
    for v in visits:
        raw = [(i, t["name"]) for i, t in enumerate(v["throws"]) if not t["corrected"]]
        best = None
        for k in range(j, min(j + window, len(journal))):
            darts = journal[k]["darts"]
            if not raw:  # alles korrigiert: nur die naechste Zeile kommt in Frage
                if len(darts) >= len(v["throws"]):
                    best = (k, 1.0)
                break
            hits = sum(1 for i, n in raw if i < len(darts) and norm(darts[i]["segment"]) == n)
            if hits == len(raw) and (best is None or best[1] < 1):
                best = (k, 1.0)
                break
        if best is None:
            pairs.append((v, None))
            continue
        pairs.append((v, journal[best[0]]))
        j = best[0] + 1
    return pairs


def reason_text(m):
    """Grund einer fehlenden Kamera (diag.missing) als Satz mit den Zahlen."""
    board = lambda: f", im Boardbereich {m['change']}" if "change" in m else ""
    extra = {"no_rise": lambda: f"Veraenderung {m.get('delta')} (noetig > {m.get('rise')}){board()}",
             "no_tip": lambda: f"Veraenderung {m.get('delta')}{board()}",
             "late": lambda: f"nach {m.get('delay', 0) / 10:.1f} s, {m.get('dist')} mm vom Dart"
                             + (" (verworfen)" if m.get("dropped") else " (als weiterer Dart angelegt)"),
             "duplicate": lambda: f"nach {m.get('dt', 0) / 10:.1f} s",
             "settle_wait": lambda: f"Abweichung vom Leerbild {m.get('diff')} %",
             "unruhig": lambda: f"{m.get('moving')} von {m.get('ticks')} Takten in Bewegung",
             "keine_stabile_phase": lambda: "kein Anstieg und keine Bewegung im Fenster"}
    return f"{m.get('text', m['reason'])} ({extra.get(m['reason'], lambda: '')()})"


def print_diag_summary(cases):
    """Warum fehlen Kameras? Darts nach Zahl der meldenden Kameras und Gruende (nur Darts mit Diagnose im Journal)."""
    rows = [c for c in cases if c.get("diag")]
    if not rows:
        return
    print(f"\nKameras je Dart ({len(rows)} Darts mit Diagnose):")
    by = {}
    for c in rows:
        k = len(c["diag"]["seen"])
        by.setdefault(k, [0, 0])
        by[k][0] += 1
        by[k][1] += c["corrected"]
    for k in sorted(by):
        n, w = by[k]
        print(f"  {k} Kamera(s): {n:4d} Darts, {w:3d} korrigiert ({100 * w / n:.1f} %)")
    wrong = sum(c["corrected"] for c in rows)
    kinds = {}
    for c in rows:
        k = c["diag"].get("unsure")
        if k:
            kinds.setdefault(k, [0, 0])
            kinds[k][0] += 1
            kinds[k][1] += c["corrected"]
    if kinds:
        hit = sum(v[1] for v in kinds.values())
        print(f"Unsicher markiert: {sum(v[0] for v in kinds.values())} von {len(rows)} Darts; {hit} von {wrong} falschen Darts "
              f"waren markiert" + (f" ({100 * hit / wrong:.0f} %)" if wrong else ""))
        for k, (n, w) in sorted(kinds.items()):
            print(f"  {k}: {n} Darts, davon {w} korrigiert ({100 * w / n:.0f} %)")
    far = [(cam, c["corrected"]) for c in rows for cam in (c["diag"].get("outlier") or {})]
    if far:
        print(f"Spitze weit abseits der anderen Kameras: {len(far)} Darts, davon {sum(w for _, w in far)} korrigiert "
              f"(je Kamera: " + ", ".join(f"cam{k} {sum(1 for c, _ in far if c == k)}x" for k in sorted({c for c, _ in far})) + ")")
    reasons = {}
    for c in rows:
        for cam, m in c["diag"]["missing"].items():
            r = reasons.setdefault((m["reason"], int(cam)), [0, 0])
            r[0] += 1
            r[1] += c["corrected"]
    if reasons:
        print("Warum eine Kamera fehlte (Grund, Kamera: Anzahl, davon bei korrigierten Darts):")
        for (reason, cam), (n, w) in sorted(reasons.items(), key=lambda kv: -kv[1][0]):
            print(f"  {reason:<20} cam{cam}: {n:3d}  ({w} bei korrigierten)")


MERGE_TICKS = 8  # Tracker-Standard: Zeitfenster eines Darts (Phasen ohne neuen Dart liegen ausserhalb)


def _pct(vals, q):
    v = sorted(vals)
    return v[min(len(v) - 1, int(q / 100 * len(v)))]


def print_change_summary(journal, cases):
    """Zusatzmessung (Journal `phases`, ab 26.10.): trennt die Veraenderung im Boardbereich seit der letzten ruhigen
    Phase (`change`) gemeldete Darts, verpasste Darts (no_rise) und Phasen ohne neuen Dart besser als `delta`?"""
    groups = {"Dart gemeldet": {}, "Dart verpasst (no_rise)": {}, "kein neuer Dart": {}}
    for entry in journal:
        phases = entry.get("phases")
        if not phases:
            continue
        ticks = [int(d["ref"].rsplit("_", 1)[1]) for d in entry["darts"] if d.get("ref")]
        for ph in phases:
            if ph["tip"]:
                key = "Dart gemeldet"
            elif any(t - 3 <= ph["tick"] <= t + MERGE_TICKS + 2 for t in ticks):
                continue  # im Fenster eines Darts: verpasst oder Nachzuegler, zaehlt ueber die Diagnose unten
            else:
                key = "kein neuer Dart"
            groups[key].setdefault(ph["cam"], []).append((ph["delta"], ph["change"]))
    for c in cases:
        for cam, m in ((c.get("diag") or {}).get("missing") or {}).items():
            if m.get("reason") == "no_rise" and "change" in m:
                groups["Dart verpasst (no_rise)"].setdefault(int(cam), []).append((m["delta"], m["change"]))
    if not any(groups.values()):
        return
    print("\nZusatzmessung je ruhiger Phase (delta = bisheriges Mass, change = Veraenderung im Boardbereich; "
          "Perzentile 5/50/95):")
    for name, by_cam in groups.items():
        for cam in sorted(by_cam):
            v = by_cam[cam]
            d, ch = [x[0] for x in v], [x[1] for x in v]
            print(f"  {name:<24} cam{cam}: {len(v):4d}  delta {_pct(d, 5):+.3f}/{_pct(d, 50):+.3f}/{_pct(d, 95):+.3f}"
                  f"  change {_pct(ch, 5):.3f}/{_pct(ch, 50):.3f}/{_pct(ch, 95):.3f}")


def pairs_from_corrections(path, journal):
    """Aufnahmen aus dem Journal mit der Wahrheit aus corrections.jsonl (Debug-Modus). Zuordnung ueber `ref` des Darts,
    die letzte Korrektur je Dart gilt; nicht korrigierte Darts gelten als richtig. Liefert (pairs, ohne_ref):
    ohne_ref = Korrekturen von Darts, die die Erkennung nicht gemeldet hatte."""
    fixes, without_ref = {}, 0
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("ref"):
            fixes[r["ref"]] = r
        else:
            without_ref += 1
    pairs = []
    for k, entry in enumerate(journal):
        if not any(d.get("ref") for d in entry["darts"]):
            continue  # Journal ohne Debug-Modus (alte Zeilen)
        throws = []
        for d in entry["darts"]:
            fix = fixes.get(d.get("ref"))
            throws.append({"name": norm(fix["corrected"]) if fix else norm(d["segment"]), "corrected": bool(fix)})
        pairs.append(({"id": k, "label": f"Aufnahme {entry['end'][5:16]}", "throws": throws}, entry))
    return pairs, without_ref


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None, help="KOPIE von scoreboard.db")
    ap.add_argument("--corrections", default=None, help="corrections.jsonl aus dem Debug-Modus (statt --db)")
    ap.add_argument("--journal", required=True)
    ap.add_argument("--debug-dir", default=None, help="Ordner der Debug-Bilder (nur fuer die Pfadangabe)")
    ap.add_argument("--since", default=None, help="nur Matches/Aufnahmen ab dieser Ortszeit, z.B. 2026-10-04T13:45")
    ap.add_argument("--export", default=None, help="Faelle als JSONL schreiben (Kandidaten fuer Wahrheitsdaten)")
    args = ap.parse_args()
    if bool(args.db) == bool(args.corrections):
        ap.error("genau eins von --db und --corrections angeben")
    if args.db and Path(args.db).name == "scoreboard.db":
        print("Hinweis: das sieht nach der echten DB aus - besser eine Kopie benutzen (geoeffnet wird nur lesend).")

    config.load().calibrate_all()  # misst das Board (calib.BOARD) wie der Dienst
    journal = [json.loads(line) for line in Path(args.journal).read_text().splitlines() if line.strip()]
    if args.since:
        journal = [j for j in journal if j["darts"][0]["time"] >= args.since]
    if not journal:
        raise SystemExit("Journal ist leer")
    if args.corrections:
        pairs, without_ref = pairs_from_corrections(args.corrections, journal)
        if without_ref:
            print(f"{without_ref} Korrekturen betreffen Darts ohne Erkennung (im Frontend ergaenzt), hier nicht ausgewertet.")
    else:
        if args.since:  # Matches, die ab dann angelegt wurden (DB speichert UTC)
            since = datetime.fromisoformat(args.since).astimezone(timezone.utc)
        else:  # Match kann vor dem ersten Dart angelegt sein
            since = datetime.fromisoformat(journal[0]["darts"][0]["time"]).astimezone(timezone.utc) - timedelta(hours=3)
        pairs = match(load_visits(args.db, since), journal)

    cam_stats, cases, unmatched = {}, [], 0
    print("Korrigierte Darts:")
    for v, entry in pairs:
        if entry is None:
            unmatched += 1
            continue
        for i, t in enumerate(v["throws"]):
            if i >= len(entry["darts"]):
                continue  # im Frontend ergaenzt, von der Erkennung nicht gemeldet
            d = entry["darts"][i]
            truth, said = t["name"], norm(d["segment"])
            wrong = t["corrected"] and truth != said  # nur Punkt verschoben, Feld gleich: kein Fehler
            for o in d["obs"]:
                st = cam_stats.setdefault(o["cam"], {"n": 0, "ok": 0, "err": [], "num": 0})
                seen = norm(o["segment"])
                st["n"] += 1
                st["ok"] += seen == truth
                st["num"] += number(seen) != number(truth) and None not in (number(seen), number(truth))
                st["err"].append(ring_error(truth, o["coords"]))
            cases.append({"visit": v["label"], "dart": i + 1, "time": d["time"], "truth": truth, "reported": said,
                          "corrected": wrong, "obs": d["obs"], "diag": d.get("diag")})
            if wrong:
                print(f"  {d['time'][11:]} {v['label']}, Dart {i + 1}: gemeldet {said} -> richtig {truth}")
                for o in d["obs"]:
                    img = o.get("image")
                    if img and args.debug_dir:
                        img = str(Path(args.debug_dir) / img)
                    print(f"      cam{o['cam']}: {norm(o['segment']):<5} Ringfehler {ring_error(truth, o['coords']):+6.1f} mm"
                          f"  {img or ''}")
                for cam, m in sorted(((d.get("diag") or {}).get("missing") or {}).items()):
                    print(f"      cam{cam}: fehlt - {reason_text(m)}")
                for cam, dist in sorted(((d.get("diag") or {}).get("outlier") or {}).items()):
                    print(f"      cam{cam}: Spitze weit abseits der anderen Kameras ({dist} mm)")

    n = len(cases)
    wrong = sum(c["corrected"] for c in cases)
    print(f"\n{n} Darts zugeordnet, davon {wrong} korrigiert ({n - wrong} richtig). "
          f"{unmatched} Aufnahmen ohne passende Journalzeile.")
    print("\nJe Kamera (Ringfehler: + = zu weit aussen, - = zu weit innen; nur Darts ausserhalb des richtigen Rings):")
    for cam in sorted(cam_stats):
        st = cam_stats[cam]
        off = [e for e in st["err"] if e]
        mean = sum(off) / len(off) if off else 0.0
        print(f"  cam{cam}: {st['ok']}/{st['n']} Feld richtig, {st['num']}x falsche Zahl, "
              f"{len(off)}x falscher Ring (Mittel {mean:+.1f} mm)")

    print_diag_summary(cases)
    print_change_summary(journal, cases)

    if args.export:
        with open(args.export, "a") as f:
            for c in cases:
                f.write(json.dumps(c) + "\n")
        print(f"\n{n} Faelle an {args.export} angehaengt (Wahrheit = Frontend; vor Uebernahme in truth.json pruefen).")


if __name__ == "__main__":
    main()
