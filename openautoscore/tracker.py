"""Zustandsautomat: aus den Bildern der drei Kameras die Ereignisfolge des Vertrags ableiten.

Eingabe: alle ~100 ms ein Bild je Kamera (push). Ausgabe: state-Daten (poc_backend.md 3.3), sobald sich etwas aendert.
Die Zeit ist die Anzahl der push-Aufrufe (Ticks), nicht die Uhrzeit, damit Wiederholungen reproduzierbar sind."""
import json
import logging
import time
from pathlib import Path

import cv2
import numpy as np

from .calib import segment_info, to_board
from .diag import TEXT, Diag, outliers, uncertain
from .detect import dart_axis, fuse_vote, intersect_consistent, new_dart_tip, tip_direction

log = logging.getLogger("openautoscore")


def _gray(img):
    return cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0)


# Verschiebt eine weitere Kamera die Position eines Darts um mehr als das (mm), wird er neu gemeldet
# ("Dart corrected"), auch bei gleichem Feld: sonst kaeme die bessere Position erst mit dem naechsten
# Dart an (Ausbullen zeigt den Abstand zur Mitte). Nach merge_ticks aendert sich die Position nicht mehr.
REPORT_MOVE_MM = 1.0

# Radius (mm) des Bildbereichs, der fuer "Board leer" zaehlt: Board (170 mm) plus Platz fuer Dartschaft und Schatten.
EMPTY_RADIUS_MM = 200


def board_mask(shape, H, radius=EMPTY_RADIUS_MM):
    """Maske (bool) des Boardbereichs im Kamerabild. H: Bild -> Boardebene (mm)."""
    pts = np.float32([[[radius * np.sin(a), -radius * np.cos(a)]] for a in np.linspace(0, 2 * np.pi, 180, endpoint=False)])
    poly = cv2.perspectiveTransform(pts, np.linalg.inv(H)).astype(np.int32)
    mask = np.zeros(shape[:2], np.uint8)
    cv2.fillPoly(mask, [poly], 255)
    return mask > 0


class _Cam:
    def __init__(self, empty, mask=None):
        self.empty = empty
        self.mask = mask  # nur hier zaehlt die Abweichung vom Leerbild (Hintergrund und Raumlicht schwanken)
        self.empty_g = _gray(empty)
        # Min/Max des Leerbilds in +-3 px: "Board leer" soll kleine Verschiebungen (Board wackelt beim Ziehen) tolerieren
        k = np.ones((7, 7), np.uint8)
        self.empty_lo, self.empty_hi = cv2.erode(self.empty_g, k), cv2.dilate(self.empty_g, k)
        self.reset()

    def empty_diff(self, g):
        """Abweichung vom Leerbild im Boardbereich, in % aller Bildpixel (damit die Schwellen unabhaengig von der
        Maske gleich bleiben), unempfindlich gegen Verschiebungen bis 3 px."""
        tol = cv2.max(cv2.subtract(self.empty_lo, g), cv2.subtract(g, self.empty_hi)) > 40
        if self.mask is not None:
            tol = tol & self.mask
        return float(tol.mean() * 100)

    def base_change(self, g):
        """Nur Diagnose, entscheidet nichts: Veraenderung seit der letzten ruhigen Phase (bzw. dem Leerbild) im
        Boardbereich, in % aller Bildpixel wie `level`. Anders als `level - base_level` (Abweichung vom Leerbild im
        ganzen Bild) verschiebt das Raumlicht ausserhalb des Boards diesen Wert nicht."""
        ref = self.empty_g if self.base is None else _gray(self.base)
        diff = cv2.absdiff(g, ref) > 40
        if self.mask is not None:
            diff = diff & self.mask
        return float(diff.mean() * 100)

    def reset(self):
        self.prev_g = None
        self.still = 0
        self.base = None  # Bild der letzten stabilen Phase; None = leeres Referenzbild
        self.base_level = 0.0
        self.empty_seen = False
        self.settled = False  # erste ruhige Phase ohne Hand nach dem Reset abgewartet


class Tracker:
    def __init__(self, empties, homographies, min_still=5, motion=0.03, rise=0.03,
                 hand_delta=2.0, empty_level=0.2, merge_ticks=8, max_darts=3, debug_dir=None,
                 journal=None, lazy_images=False, sample=0):
        self.cams = {c: _Cam(e, board_mask(e.shape, homographies[c])) for c, e in empties.items()}
        self.H = homographies
        self.tdir = {c: tip_direction(H) for c, H in homographies.items()}  # Spitzenseite je Kamera aus der Kalibrierung
        self.min_still, self.motion, self.rise = min_still, motion, rise
        self.hand_delta, self.empty_level = hand_delta, empty_level
        self.merge_ticks, self.max_darts = merge_ticks, max_darts
        self.debug_dir = Path(debug_dir) if debug_dir else None  # je erkannter Spitze Vorher/Nachher-Bild speichern
        self.journal = Path(journal) if journal else None  # je Aufnahme eine JSON-Zeile (scripts/corrections.py)
        # lazy_images: Bilder bleiben im Speicher und werden nur fuer korrigierte Darts (keep) und jeden sample-ten
        # unkorrigierten Dart beim Reset geschrieben. Sonst (Standard) wird jedes Bild sofort geschrieben.
        self.lazy_images, self.sample, self._sampled = lazy_images, sample, 0
        self._saved = set()  # im lazy-Modus tatsaechlich geschriebene Bilder (nur diese nennt das Journal)
        self.diag = Diag(merge_ticks)  # reine Beobachtung: warum fehlt eine Kamera (siehe diag.py)
        self.diag_messages = False  # Meldungen fuer das Frontend nur im Debug-Modus erzeugen
        self.names = {}  # {cam: Anzeigename} fuer Meldungen
        self.darts = []
        self.tick = 0
        self.reset()

    # --- Zustand ---
    def reset(self):
        """Board leer: neue Aufnahme. Liefert den Reset-Zustand."""
        self._finish_windows(force=True)
        if self.darts and self.debug_dir and self.lazy_images and self.sample > 0:
            for d in self.darts:
                if not d.get("kept"):
                    self._sampled += 1
                    if self._sampled % self.sample == 0:
                        self.keep(d["ref"])
        if self.darts and self.journal:
            self._write_journal()
        self._saved.clear()
        self.phases = []  # Diagnose: jede ausgewertete ruhige Phase je Kamera (Journal `phases`, nur Beobachtung)
        self.darts = []  # {"pts": [...], "cams": {...}, "tick": int, "pos": array, "time": str, "obs": [...]}
        self.takeout = False
        self.hand_ticks = 0
        for cam in self.cams.values():
            cam.reset()
        return self._state("Throw", "Reset")

    def _state(self, status, event):
        throws = []
        for d in self.darts:
            coords, seg = segment_info(d["pos"])
            throws.append({"bouncer": False, "coords": coords, "segment": seg, "ref": d["ref"]})
        return {"status": status, "numThrows": len(throws), "throws": throws, "running": True, "event": event}

    # --- Eingabe ---
    def push(self, frames):
        """frames: {cam: BGR-Bild}. Gibt eine Liste neuer state-Daten zurueck (meist leer)."""
        self.tick += 1
        out = []
        hand_cams = 0
        new = []  # (cam, Boardpunkt, Debug-Bild oder None)
        for c, cam in self.cams.items():
            g = _gray(frames[c])
            level = float((cv2.absdiff(g, cam.empty_g) > 40).mean() * 100)
            moving = cam.prev_g is None or (cv2.absdiff(g, cam.prev_g) > 25).mean() * 100 >= self.motion
            cam.prev_g = g
            self.diag.tick(c, self.tick, moving, level)
            hand_cams += level - cam.base_level >= self.hand_delta  # Hand = deutlich mehr Abweichung als die liegenden Darts
            cam.still = 0 if moving else cam.still + 1
            if cam.still != self.min_still:
                continue
            # stabile Phase gerade bestaetigt
            if self.takeout:
                cam.empty_seen = cam.empty_diff(g) < self.empty_level
            elif not cam.settled:
                # Nach dem Reset (Takeout beendet, manueller Reset, Start): die erste ruhige Phase ohne Hand wird nur
                # Basis. Sonst meldet eine Kamera, die Hand/Arm noch kurz sah, Reste davon als neuen Dart.
                diff = cam.empty_diff(g)
                if diff < self.empty_level + self.hand_delta:
                    cam.settled = True
                    cam.base, cam.base_level = frames[c], level
                else:
                    self.diag.note(self.tick, c, "settle_wait", diff=round(diff, 2))
                continue
            else:
                # Beobachtung fuer das Journal (`phases`): zweites Mass fuer "neuer Dart", aendert nichts am Ablauf
                change = round(cam.base_change(g), 3)
                delta = round(level - cam.base_level, 3)
                phase = {"tick": self.tick, "cam": c, "delta": delta, "change": change, "tip": False}
                self.phases.append(phase)
                if level - cam.base_level > self.rise:
                    tip = new_dart_tip(frames[c], cam.empty if cam.base is None else cam.base, tdir=self.tdir[c])
                    if tip is not None:
                        phase["tip"] = True
                        p = to_board(self.H[c], tip)
                        line = dart_axis(frames[c], cam.empty if cam.base is None else cam.base, tip, self.H[c],
                                         tdir=self.tdir[c])
                        img = self._save_debug(c, cam.empty if cam.base is None else cam.base, frames[c]) \
                            if self.debug_dir else None
                        new.append((c, p, img, tip, line))
                    else:
                        self.diag.note(self.tick, c, "no_tip", delta=delta, change=change)
                else:
                    self.diag.note(self.tick, c, "no_rise", delta=delta, rise=self.rise, change=change)
            if level > cam.base_level - self.rise:  # Ausreisser nach unten (Hand verdeckt) nicht als Basis
                cam.base, cam.base_level = frames[c], level

        # Hand im Bild bei liegenden Darts: Takeout laeuft (ein einzelner Dart-Einschlag faellt nur in einer Kamera so stark auf)
        hand = hand_cams >= 2
        if hand and self.darts and not self.takeout:
            self.hand_ticks += 1
            if self.hand_ticks >= 2:
                self.takeout = True
                self._say("Takeout gestartet")
                out.append(self._state("Takeout in progress", "Takeout started"))
        elif not hand:
            self.hand_ticks = 0

        for c, p, img, tip, line in new:
            out.append(self._add_dart(c, p, img, tip, line))
        out = [o for o in out if o]
        self._finish_windows()

        # Takeout beendet: Board in der Mehrheit der Kameras leer und stabil
        if self.takeout and sum(cam.empty_seen for cam in self.cams.values()) >= 2:
            out.append(self.reset() | {"event": "Takeout finished"})
            self._say("Takeout beendet")
        return out

    def debug_snapshot(self):
        """Kopie der Darts fuer das Debug-Overlay (unter dem Lock des Dienstes aufrufen)."""
        out = []
        for i, d in enumerate(self.darts):
            out.append({"n": i + 1, "pos": [float(d["pos"][0]), float(d["pos"][1])],
                        "segment": segment_info(d["pos"])[1]["name"],
                        "obs": [{"cam": o["cam"], "segment": o["segment"], "tip_px": o["tip_px"]} for o in d["obs"]]})
        return out, ("Takeout" if self.takeout else "Throw")

    # --- Diagnose (nur Beobachtung) ---
    def _name(self, cam):
        return self.names.get(cam, f"Kamera {cam}")

    def _say(self, text, level="info"):
        if self.diag_messages:
            self.diag.say(text, level)

    def pop_messages(self):
        return self.diag.pop_messages()

    def _mark_late(self, d, cam, age, dist, dropped):
        """Spaete Beobachtung nachtragen: das Fenster des Darts war schon ausgewertet (und ohne diese Kamera)."""
        missing = d.get("diag", {}).get("missing", {})
        if cam not in missing:
            return
        missing[cam] = {"reason": "late", "text": TEXT["late"], "delay": age, "dist": round(dist, 1), "dropped": dropped}
        if self.diag_messages:
            idx = self.darts.index(d) + 1
            what = "verworfen" if dropped else "als weiterer Dart angelegt"
            self.diag.say(f"Dart {idx}: {self._name(cam)} meldete ihn erst nach {age / 10:.1f} s ({what})", "warn")

    def _finish_windows(self, force=False):
        """Darts, deren Zeitfenster geschlossen ist (oder alle bei force), diagnostizieren und melden."""
        for i, d in enumerate(self.darts):
            if "diag" in d or not (force or self.tick > d["tick"] + self.merge_ticks + 2):
                continue
            d["diag"] = self.diag.diagnose(d, list(self.cams))
            far = outliers({o["cam"]: p for o, p in zip(d["obs"], d["pts"])})
            if far:
                d["diag"]["outlier"] = far
            unsure = uncertain({o["cam"]: o["segment"] for o in d["obs"]})
            if unsure:
                d["diag"]["unsure"] = unsure
            if not self.diag_messages:
                continue
            seg = segment_info(d["pos"])[1]["name"]
            seen, missing = d["diag"]["seen"], d["diag"]["missing"]
            text = f"Dart {i + 1}: {seg} ({', '.join(self._name(c) for c in seen)})"
            if unsure == "zwei Kameras uneinig":
                text += " · uneinig: " + " / ".join(f"{self._name(o['cam'])} {o['segment']}" for o in d["obs"])
            elif unsure:
                text += f" · {unsure}"
            parts = [f"{self._name(c)}: {m['text']}" for c, m in missing.items()]
            parts += [f"{self._name(c)}: Spitze weit abseits ({dist:.0f} mm)" for c, dist in far.items()]
            if parts:
                text += " · " + " · ".join(parts)
            # rot nur bei den Darts, die in den Daten oft falsch waren (zwei Kameras uneinig); nur eine Kamera: orange
            level = "unsure" if unsure == "zwei Kameras uneinig" else "warn" if (parts or unsure) else "info"
            self.diag.say(text, level)

    def _save_debug(self, cam, pre, post):
        """Vorher- und Nachher-Bild nebeneinander, unbearbeitet (Fehlersuche, Trainingsdaten; Spitze im Journal).
        Liefert (Dateiname, Bild); geschrieben wird sofort, im lazy-Modus erst durch keep()."""
        name = f"{time.strftime('%H%M%S')}_t{self.tick}_cam{cam}.jpg"
        img = np.hstack([pre, post])
        if not self.lazy_images:
            self._write_image(name, img)
        return name, img

    def _write_image(self, name, img):
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(self.debug_dir / name), img)

    def keep(self, ref):
        """Bilder des Darts `ref` (nur lazy-Modus) schreiben. Liefert die Dateinamen; leer, wenn es den Dart nicht
        (mehr) gibt oder der Modus aus ist. Der Journal-Eintrag der Aufnahme nennt sie dann."""
        d = next((d for d in self.darts if d["ref"] == ref), None)
        if d is None or not self.debug_dir or not self.lazy_images:
            return []
        d["kept"] = True
        names = []
        for o in d["obs"]:
            img = d["imgs"].pop(o["cam"], None)
            if img is not None:
                self._write_image(o["image"], img)
                self._saved.add(o["image"])
            if o.get("image") in self._saved:
                names.append(o["image"])
        return names

    def _write_journal(self):
        """Aufnahme mit allen Kamerabeobachtungen anhaengen, damit Korrekturen im Scoreboard spaeter zuzuordnen sind."""
        darts = []
        for d in self.darts:
            coords, seg = segment_info(d["pos"])
            obs = [o if not self.lazy_images or o["image"] in self._saved else {**o, "image": None} for o in d["obs"]]
            darts.append({"time": d["time"], "ref": d["ref"], "segment": seg["name"], "coords": coords, "obs": obs,
                          "diag": d.get("diag")})
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        with self.journal.open("a") as f:
            f.write(json.dumps({"end": time.strftime("%Y-%m-%dT%H:%M:%S"), "darts": darts,
                                "phases": self.phases}) + "\n")
        self._saved.clear()

    def _add_dart(self, cam, p, img=None, tip=None, line=None):
        coords, seg = segment_info(p)
        log.info("  cam%s sieht %s bei (%.3f, %.3f)", cam, seg["name"], coords["x"], coords["y"])
        if self.takeout:
            return None
        name, arr = img if img else (None, None)
        obs = {"cam": cam, "segment": seg["name"], "coords": coords, "image": name,
               "tip_px": None if tip is None else [round(float(tip[0]), 1), round(float(tip[1]), 1)],
               "axis": None if line is None else [[round(float(v), 2) for v in line[0]], [round(float(v), 4) for v in line[1]]]}
        for d in self.darts:  # derselbe Dart, von einer anderen Kamera spaeter bemerkt: Position verbessern
            if self.tick - d["tick"] <= self.merge_ticks and cam not in d["cams"]:
                before, before_pos = segment_info(d["pos"])[1]["name"], d["pos"]
                d["pts"].append(p)
                d["cams"].add(cam)
                d["obs"].append(obs)
                self._hold_image(d, cam, name, arr)
                if line is not None:
                    d["lines"].append(line)
                    d["line_pts"].append(p)
                d["pos"] = self._fuse(d)
                # melden, wenn sich das Segment aendert oder der Punkt merklich wandert (REPORT_MOVE_MM)
                moved = float(np.linalg.norm(np.asarray(d["pos"], float) - np.asarray(before_pos, float)))
                changed = segment_info(d["pos"])[1]["name"] != before or moved > REPORT_MOVE_MM
                return self._state(self._status(), "Dart corrected") if changed else None
        for d in self.darts:  # Diagnose: Beobachtung, die zu keinem offenen Zeitfenster passt (Verhalten bleibt gleich)
            age = self.tick - d["tick"]
            if age <= self.merge_ticks and cam in d["cams"]:
                self.diag.note(self.tick, cam, "duplicate", dt=age)
            elif age > self.merge_ticks and age <= 40 and cam not in d["cams"]:
                dist = float(np.linalg.norm(np.asarray(p, float) - d["pos"]))
                if dist < 15:  # liegt dort, wo schon ein Dart steckt: vermutlich dieser, nur zu spaet bemerkt
                    dropped = len(self.darts) >= self.max_darts
                    self.diag.note(self.tick, cam, "late", delay=age, dist=round(dist, 1), dropped=dropped)
                    self._mark_late(d, cam, age, dist, dropped)
        if len(self.darts) >= self.max_darts:
            return None
        self.darts.append({"pts": [p], "lines": [line] if line is not None else [],
                           "line_pts": [p] if line is not None else [], "cams": {cam}, "tick": self.tick,
                           "pos": np.asarray(p, float),
                           "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "obs": [obs], "imgs": {}})
        self.darts[-1]["ref"] = f"{self.darts[-1]['time']}_{self.tick}"  # eindeutig auch ueber Neustarts (Ticks beginnen bei 0)
        self._hold_image(self.darts[-1], cam, name, arr)
        return self._state(self._status(), "Throw detected")

    def _hold_image(self, d, cam, name, arr):
        """lazy-Modus: Bild bis keep()/Reset im Speicher halten (war der Dart schon gesichert, gleich schreiben)."""
        if arr is None or not self.lazy_images:
            return
        if d.get("kept"):
            self._write_image(name, arr)
            self._saved.add(name)
        else:
            d["imgs"][cam] = arr

    @staticmethod
    def _fuse(d, max_jump=40.0):
        """Ab zwei Kameras: Schnittpunkt der Dartachsen (robust gegen verdeckte Spitzen). Sonst bzw. wenn der Schnitt
        von allen Spitzen weit weg liegt (Achse falsch gefunden): Mehrheit der Spitzenpunkte.
        Plausibel heisst: nahe an irgendeiner Spitze, nicht nahe am Mehrheitspunkt. Bei zwei uneinigen Kameras ist der
        Mehrheitspunkt einfach die erste Kamera; liegt deren Spitze daneben, wuerde sonst ein richtiger Schnitt bei der
        Spitze der zweiten verworfen (drei Darts vom 21.10.)."""
        vote = fuse_vote(d["pts"], lambda q: segment_info(q)[1]["name"])
        if len(d["lines"]) >= 2:
            # line_pts: Spitze je Achse (fehlt in aelteren Aufrufern wie offline_eval: dann Spitzen = pts)
            tips = d.get("line_pts", d["pts"])
            x = intersect_consistent(list(zip(tips, d["lines"])))
            if x is not None and min(np.linalg.norm(x - np.asarray(p, float)) for p in tips) < max_jump:
                return x
        return vote

    def _status(self):
        return "Takeout" if len(self.darts) >= self.max_darts else "Throw"
