"""Diagnose der Erkennung: warum hat eine Kamera einen Dart nicht gemeldet?

Rein beobachtend: der Tracker notiert bei jeder bestaetigten stabilen Phase einer Kamera, was er entschieden hat
(`note`), und fuehrt je Kamera einen kurzen Verlauf (`tick`). Wenn das Zeitfenster eines Darts (merge_ticks) geschlossen
ist, wertet `diagnose` aus, welche Kameras gefehlt haben und warum. Aenderungen am Erkennungsverhalten gibt es nicht."""
from collections import deque

# Wichtigster Grund zuerst: Wenn mehrere Notizen im Fenster liegen, gewinnt die mit dem kleinsten Rang.
PRIORITY = {"late": 0, "duplicate": 1, "no_tip": 2, "no_rise": 3, "settle_wait": 4}
TEXT = {
    "late": "zu spät gemeldet",
    "duplicate": "meldet den Dart doppelt",
    "no_tip": "Spitze nicht gefunden",
    "no_rise": "keine Veränderung im Bild",
    "settle_wait": "wartete nach Reset noch auf Ruhe",
    "unruhig": "Bild unruhig",
    "keine_stabile_phase": "keine ruhige Phase",
}


OUTLIER_FAR_MM = 100.0  # Spitze weiter als das von allen anderen Kameras entfernt ...
OUTLIER_AGREE_MM = 40.0  # ... waehrend diese untereinander uebereinstimmen
OUTLIER_BOARD_MM = 175.0  # und auf dem Board liegen: bei Fehlwuerfen (Matte) streuen die Punkte durch die Parallaxe


def outliers(points):
    """Kameras, deren Spitze weit abseits der uebrigen liegt. points: {cam: (x, y) mm} (mindestens drei Kameras).
    Liefert {cam: Abstand zur naechsten anderen Spitze in mm}. Nur Beobachtung: ein Fehlwurf (alle Spitzen ausserhalb
    des Boards oder alle verschieden) gilt nicht als Ausreisser."""
    cams = list(points)
    if len(cams) < 3:
        return {}
    dist = lambda a, b: float(((points[a][0] - points[b][0]) ** 2 + (points[a][1] - points[b][1]) ** 2) ** 0.5)
    out = {}
    for c in cams:
        others = [o for o in cams if o != c]
        near = min(dist(c, o) for o in others)
        agree = all(dist(a, b) < OUTLIER_AGREE_MM for i, a in enumerate(others) for b in others[i + 1:])
        on_board = all((points[o][0] ** 2 + points[o][1] ** 2) ** 0.5 <= OUTLIER_BOARD_MM for o in others)
        if near > OUTLIER_FAR_MM and agree and on_board:
            out[c] = round(near, 1)
    return out


def norm_segment(name):
    """Segmentname vereinheitlichen: Fehlwuerfe heissen bei den Kameras M<Zahl>, im Scoreboard "0"."""
    return "Miss" if name == "0" or name.startswith("M") else name


def uncertain(segments):
    """Grund, warum ein Dart unsicher ist, oder None. segments: {cam: Segmentname dieser Kamera}.
    Unsicher: nur eine Kamera, oder genau zwei Kameras, die verschiedene Felder melden (dann entscheidet bei der
    Fusion praktisch die Reihenfolge). Bei drei Kameras gewinnt die Mehrheit, das gilt als sicher."""
    names = {c: norm_segment(s) for c, s in segments.items()}
    if len(names) == 1:
        return "nur eine Kamera"
    if len(names) == 2 and len(set(names.values())) == 2:
        return "zwei Kameras uneinig"
    return None


class Diag:
    def __init__(self, merge_ticks, hist=60, notes=300):
        self.merge_ticks = merge_ticks
        self.hist = {}  # cam -> deque[(tick, moving, level)]
        self.notes = deque(maxlen=notes)  # {tick, cam, kind, ...}
        self.hist_len = hist
        self.messages = []  # [(stufe, text)], vom Dienst abgeholt

    def tick(self, cam, tick, moving, level):
        self.hist.setdefault(cam, deque(maxlen=self.hist_len)).append((tick, bool(moving), level))

    def note(self, tick, cam, kind, **info):
        self.notes.append({"tick": tick, "cam": cam, "kind": kind, **info})

    def say(self, text, level="info"):
        self.messages.append((level, text))

    def pop_messages(self):
        out, self.messages = self.messages, []
        return out

    def diagnose(self, dart, cams):
        """{"seen": [cam, ...], "missing": {cam: {"reason": .., "text": .., ...}}} fuer einen Dart (dart["tick"] = erster
        Tick, dart["cams"] = Kameras, die ihn gemeldet haben). cams: alle Kamera-Ids."""
        t0, lo, hi = dart["tick"], dart["tick"] - 3, dart["tick"] + self.merge_ticks + 2
        seen = sorted(dart["cams"])
        missing = {}
        for cam in cams:
            if cam in dart["cams"]:
                continue
            notes = [n for n in self.notes if n["cam"] == cam and lo <= n["tick"] <= hi and n["kind"] in PRIORITY]
            if notes:
                best = min(notes, key=lambda n: (PRIORITY[n["kind"]], -n["tick"]))
                info = {k: v for k, v in best.items() if k not in ("cam", "kind", "tick")}
                missing[cam] = {"reason": best["kind"], "text": TEXT[best["kind"]], "dt": best["tick"] - t0, **info}
                continue
            rows = [r for r in self.hist.get(cam, ()) if lo <= r[0] <= hi]
            moving = sum(r[1] for r in rows)
            reason = "unruhig" if rows and moving * 2 >= len(rows) else "keine_stabile_phase"
            missing[cam] = {"reason": reason, "text": TEXT[reason], "moving": moving, "ticks": len(rows)}
        return {"seen": seen, "missing": missing}
