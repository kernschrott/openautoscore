"""Konfiguration aus config.toml (Kameras, Port, Referenzbilder)."""
import os
import logging
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import calib
from .calib import calibrate
from .paths import APP_DIR, DATA_DIR

ROOT = DATA_DIR  # im Repo der Projektordner, als Windows-Programm %LOCALAPPDATA%\openautoscore
WIDTH, HEIGHT = 1280, 720  # Erkennung und label20 sind auf diese Aufloesung abgestimmt


log = logging.getLogger("openautoscore")
WINDOWS = sys.platform == "win32"
WIN_PREFIX = "win:"  # Windows: Geraet = "win:<Name>#<n>" (n-te Kamera dieses Namens), der Index aendert sich beim Umstecken


def _win_names():
    """Namen der DirectShow-Videogeraete in Index-Reihenfolge (leer, wenn pygrabber fehlt)."""
    try:
        import comtypes
        from pygrabber.dshow_graph import FilterGraph
        comtypes.CoInitialize()  # der Aufruf kommt auch aus Threads
        return list(FilterGraph().get_input_devices())
    except Exception:
        return []


def _win_id(name, n):
    return f"{WIN_PREFIX}{name.replace(chr(34), '_').replace(chr(92), '_')}#{n}"


def _win_index(device):
    """DirectShow-Index zu "win:<Name>#<n>" (oder "win:#<i>" / reine Zahl); None, wenn die Kamera nicht (mehr) da ist."""
    spec = str(device)[len(WIN_PREFIX):] if str(device).startswith(WIN_PREFIX) else str(device)
    if spec.lstrip("#").isdigit():
        return int(spec.lstrip("#"))
    for i, (path, _) in enumerate(_win_devices()):
        if path == device:
            return i
    return None


def _win_devices():
    """[(Geraete-Id, Name)] in Index-Reihenfolge."""
    seen = {}
    out = []
    for name in _win_names():
        n = seen[name] = seen.get(name, -1) + 1
        out.append((_win_id(name, n), name))
    return out


def open_camera(device):
    """Kamera mit MJPG in WIDTH x HEIGHT oeffnen (ohne Vorgabe liefert OpenCV oft nur 640x480).
    Linux: V4L2-Pfad, Windows: DirectShow (Fallback Media Foundation) ueber den Namen der Kamera."""
    if WINDOWS:
        idx = _win_index(device)
        if idx is None:
            return cv2.VideoCapture()  # isOpened() ist False, der Aufrufer meldet "nicht lesbar"
        # Das Backend zaehlt erst, wenn ein Bild kommt: DirectShow oeffnet manche Kameras (z.B. durchgereichte USB-Geraete
        # in einer VM), liefert dann aber nichts; die Windows-Kamera-App nutzt Media Foundation.
        for name, backend in (("DirectShow", cv2.CAP_DSHOW), ("Media Foundation", cv2.CAP_MSMF)):
            cap = win_capture(idx, backend)
            ok = cap.isOpened() and cap.read()[0]
            log.info("Kamera %s (Index %d) ueber %s: %s, %dx%d %s", device, idx, name, "Bild" if ok else "KEIN Bild",
                     cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT), _fourcc(cap))
            if ok:
                return cap
            cap.release()
        return cv2.VideoCapture()  # isOpened() ist False
    return _configure(cv2.VideoCapture(device, cv2.CAP_V4L2))


def win_capture(idx, backend, width=WIDTH, height=HEIGHT):
    """Windows: MJPG und Groesse schon beim Oeffnen vorgeben. Nachtraegliches set() (erst FOURCC, dann Groesse) landet
    unter DirectShow oft bei unkomprimiertem YUY2, das auf einem USB-2-Bus die Bandbreite fuer eine zweite Kamera
    aufbraucht; mit den Parametern im Konstruktor laufen drei Kameras 1280x720 gleichzeitig."""
    return cv2.VideoCapture(idx, backend, [cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"),
                                           cv2.CAP_PROP_FRAME_WIDTH, width, cv2.CAP_PROP_FRAME_HEIGHT, height])


def _fourcc(cap):
    v = int(cap.get(cv2.CAP_PROP_FOURCC))
    return "".join(chr((v >> (8 * i)) & 255) for i in range(4)) if v > 0 else "?"


def _configure(cap):
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
    return cap


@dataclass
class Camera:
    id: int
    name: str
    device: str
    label20: tuple | None = None  # Klick auf die 20; nur Rueckfall, wenn die Drehung nicht automatisch erkannt wird


@dataclass
class Config:
    port: int
    empty_dir: Path
    cameras: dict  # id -> Camera
    path: Path | None = None  # config.toml, aus der geladen wurde (fuer set_label20)
    # Debug-Modus (Browser-Schalter): Bilder korrigierter Darts, Journal, Stichprobe unkorrigierter (jeder N-te, 0 = aus)
    debug_dir: Path = ROOT / "frames/live/debug"
    journal: Path = ROOT / "frames/live/journal.jsonl"
    debug_sample: int = 5

    @property
    def ids(self):
        return tuple(self.cameras)

    def empty_path(self, cam_id):
        return self.empty_dir / f"cam{cam_id}.jpg"

    def load_empty(self):
        """{id: leeres Referenzbild}; FileNotFoundError mit Hinweis auf setup_cameras.py, falls eins fehlt."""
        out = {}
        for i in self.cameras:
            img = cv2.imread(str(self.empty_path(i)))
            if img is None:
                raise FileNotFoundError(f"Referenzbild {self.empty_path(i)} fehlt - zuerst scripts/setup_cameras.py ausfuehren")
            out[i] = img
        return out

    def calibrate_all(self, empty=None, refined=True, info=None):
        """{id: H}. refined: Board aus allen Kameras vermessen (calib.BOARD wird gesetzt) und jede Kamera an die
        gemessenen Ringkanten anpassen. refined=False: nur gruene Bloecke und Normmasse (Stand bis 04.10.).
        info (dict) wird {id: Kennzahlen der Kalibrierung} (Stufe, Blockfehler, Drehung, refined) gefuellt;
        info[id]["rotation"]: "auto", "click" (Klick auf die 20 als Rueckfall), "missing" (Klick noetig) oder
        "click_bad" (Klick passt nicht, neu klicken). Scheitert eine Kamera, nennt der ValueError die Kamera. Fehlt
        nur der Klick auf die 20, werden erst alle Kameras probiert; danach calib.RotationUnknown mit allen Namen."""
        empty = empty or self.load_empty()
        info = {} if info is None else info
        H, missing = {}, []
        for i, cam in self.cameras.items():
            info[i] = {}
            try:
                H[i] = self._calibrate_camera(empty[i], cam, info[i])
            except ValueError as e:
                if info[i].get("rotation") not in ("missing", "click_bad"):
                    raise ValueError(f"Kamera {cam.name} ({i}): {e}") from e
                missing.append(cam.name)  # Klick auf die 20 fehlt oder passt nicht: erst alle Kameras probieren
        if missing:
            raise calib.RotationUnknown(f"Drehung nicht erkannt ({', '.join(missing)}): "
                                        "im Bild auf die aufgedruckte 20 klicken")
        if not refined:
            return H
        calib.BOARD.update(calib.measure_board(empty, H))
        return {i: calib.refine(empty[i], H[i], info=info[i]) for i in H}

    @staticmethod
    def _calibrate_camera(img, cam, info):
        """Drehung zuerst automatisch (Ziffern im Nummernring). Gelingt das nicht, gilt der Klick auf die 20, falls
        vorhanden. Weichen beide ab, steht eine Warnung im Log (der Klick wird dann nicht benutzt). Setzt
        info["rotation"] (siehe calibrate_all)."""
        try:
            H = calibrate(img, None, info=info)
        except calib.RotationUnknown:
            if cam.label20 is None:
                info["rotation"] = "missing"
                raise
            log.warning("Kamera %s: Drehung nicht automatisch erkannt, nehme den Klick auf die 20", cam.name)
            return Config._calibrate_click(img, cam, info)
        except ValueError:
            if cam.label20 is None:
                raise
            log.warning("Kamera %s: automatische Kalibrierung gescheitert, nehme den Klick auf die 20", cam.name)
            return Config._calibrate_click(img, cam, info)
        info["rotation"] = "auto"
        if cam.label20 is not None:
            try:
                Hc = calibrate(img, cam.label20)
                if not np.allclose(Hc / Hc[2, 2], H / H[2, 2], atol=1e-6):
                    log.warning("Kamera %s: automatische Drehung weicht vom Klick auf die 20 ab (automatisch gilt)",
                                cam.name)
            except ValueError:
                pass
        return H

    @staticmethod
    def _calibrate_click(img, cam, info):
        try:
            H = calibrate(img, cam.label20, info=info)
        except ValueError:
            info["rotation"] = "click_bad"
            raise
        info["rotation"] = "click"
        return H

    # Pruefung des Berichts (Dev-Kameras: ~970 Kantenpaare, Mittel 0,1 mm, Streuung 0,9 mm)
    REPORT_MIN_EDGES, REPORT_MAX_MEAN_MM, REPORT_MAX_STD_MM = 300, 1.0, 2.0

    def calibration_report(self, empty, H, info=None):
        """Bericht zur Kalibrierung {id: {...}}: Restfehler der Ringkanten je Kamera (Mittel/Streuung in mm), dazu
        Kennzahlen aus calibrate_all (info) und ok = Kalibrierung plausibel. Setzt voraus, dass calib.BOARD schon
        gemessen ist (calibrate_all)."""
        out = {}
        for i, cam in self.cameras.items():
            _, errs, _ = calib.ring_edges(empty[i], H[i])
            r = {"edges": int(len(errs)),
                 "mean_mm": float(np.mean(errs)) if len(errs) else None,
                 "std_mm": float(np.std(errs)) if len(errs) else None}
            r.update((info or {}).get(i, {}))
            r["ok"] = bool(r.get("refined", True) and r["edges"] >= self.REPORT_MIN_EDGES
                           and abs(r["mean_mm"]) <= self.REPORT_MAX_MEAN_MM and r["std_mm"] <= self.REPORT_MAX_STD_MM)
            out[i] = r
        return out

    def _replace_field(self, cam_id, field, value):
        """`field = ...` im [[cameras]]-Block der Kamera in config.toml ersetzen (Kommentare und uebrige Zeilen bleiben)."""
        if self.path is None or cam_id not in self.cameras:
            raise KeyError(cam_id)
        text = self.path.read_text()
        pattern = re.compile(r"(\[\[cameras\]\][^\[]*?\bid\s*=\s*%d\b[^\[]*?\b%s\s*=\s*)(\[[^\]]*\]|\"[^\"]*\")"
                             % (cam_id, field))
        new, n = pattern.subn(lambda m: m.group(1) + value, text, count=1)
        if n != 1:
            raise ValueError(f"{field} fuer Kamera {cam_id} in {self.path} nicht gefunden")
        self.path.write_text(new)

    def set_label20(self, cam_id, xy):
        """label20 der Kamera in config.toml ersetzen und im Speicher setzen."""
        x, y = (int(round(v)) for v in xy)
        try:
            self._replace_field(cam_id, "label20", f"[{x}, {y}]")
        except ValueError:  # noch kein label20 im Block: hinter device einfuegen
            pat = re.compile(r"(\[\[cameras\]\][^\[]*?\bid\s*=\s*%d\b[^\[]*?\bdevice\s*=\s*\"[^\"]*\"[^\n]*)" % cam_id)
            new, n = pat.subn(lambda m: f"{m.group(1)}\nlabel20 = [{x}, {y}]", self.path.read_text(), count=1)
            if n != 1:
                raise
            self.path.write_text(new)
        self.cameras[cam_id].label20 = (x, y)

    def clear_label20(self, cam_id):
        """label20 der Kamera aus config.toml entfernen (Drehung wird dann nur noch automatisch bestimmt)."""
        if self.path is None or cam_id not in self.cameras:
            raise KeyError(cam_id)
        pat = re.compile(r"(\[\[cameras\]\][^\[]*?\bid\s*=\s*%d\b[^\[]*?)\n?[ \t]*label20\s*=\s*\[[^\]]*\][ \t]*" % cam_id)
        self.path.write_text(pat.sub(lambda m: m.group(1), self.path.read_text(), count=1))
        self.cameras[cam_id].label20 = None
    def set_device(self, cam_id, device):
        """Geraet der Kamera setzen. Gehoert es schon einer anderen Kamera, tauschen beide ihre Geraete samt label20
        (die 20 liegt im Bild der physischen Kamera, nicht der Position). Bei einem neuen Geraet bleibt label20 stehen
        und muss im Bild neu gesetzt werden. Liefert die Ids der geaenderten Kameras."""
        if cam_id not in self.cameras:
            raise KeyError(cam_id)
        old = self.cameras[cam_id].device
        if device == old:
            return []
        other = next((c for c in self.cameras.values() if c.id != cam_id and c.device == device), None)
        self._replace_field(cam_id, "device", f'"{device}"')
        self.cameras[cam_id].device = device
        if other:
            self._replace_field(other.id, "device", f'"{old}"')
            other.device = old
            mine, theirs = self.cameras[cam_id].label20, other.label20
            for cid, xy in ((cam_id, theirs), (other.id, mine)):
                self.set_label20(cid, xy) if xy is not None else self.clear_label20(cid)
        return [cam_id] + ([other.id] if other else [])


def list_devices(current=()):
    """Auswaehlbare Kameras: Aufnahme-Geraete (index0) unter /dev/v4l/by-path (fester USB-Port), je Geraet einmal
    (der Treiber legt teils zwei Pfade usb-/usbv2- an). current: Geraete aus der Konfiguration, die immer erscheinen
    (z.B. v4l2loopback). Liefert [{"path", "node", "name"}]."""
    if WINDOWS:
        out = [{"path": path, "node": f"Index {i}", "name": name} for i, (path, name) in enumerate(_win_devices())]
        known = {d["path"] for d in out}
        out += [{"path": dev, "node": "nicht angeschlossen", "name": str(dev)} for dev in current if dev not in known]
        return out
    by_path = Path("/dev/v4l/by-path")
    found = {}
    for link in sorted(by_path.glob("*-video-index0")) if by_path.is_dir() else []:
        node = os.path.realpath(link)
        if node not in found or ("usbv2" in found[node].name and "usbv2" not in link.name):
            found[node] = link
    paths = {node: str(link) for node, link in found.items()}
    for dev in sorted(Path("/dev").glob("video*")):  # ohne by-path-Link (z.B. v4l2loopback), nur Aufnahme-Knoten (index0)
        try:
            if Path("/sys/class/video4linux", dev.name, "index").read_text().strip() == "0":
                paths.setdefault(os.path.realpath(dev), str(dev))
        except OSError:
            pass
    for dev in current:
        paths.setdefault(os.path.realpath(dev), dev)
    out = []
    for node, path in sorted(paths.items()):
        try:
            name = Path("/sys/class/video4linux", os.path.basename(node), "name").read_text().strip()
        except OSError:
            name = ""
        out.append({"path": path, "node": node, "name": name})
    return out


def ensure_config(path):
    """Fehlt die Config, aus packaging/config.default.toml neu anlegen (unter Linux mit /dev/videoN statt "win:#N")."""
    if path.exists():
        return
    text = (APP_DIR / "packaging" / "config.default.toml").read_text()
    if not WINDOWS:
        text = re.sub(r'"win:#(\d+)"', r'"/dev/video\1"', text)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    log.warning("%s fehlt - neue Config aus der Vorlage angelegt; Kameras und label20 pruefen", path)


def load(path=None):
    path = Path(path or os.environ.get("OPENAUTOSCORE_CONFIG", ROOT / "config.toml"))
    ensure_config(path)
    raw = tomllib.loads(path.read_text())
    cams = {c["id"]: Camera(c["id"], c.get("name", f"Kamera {c['id']}"), c["device"],
                  tuple(c["label20"]) if "label20" in c else None)
            for c in raw["cameras"]}
    empty_dir = Path(raw.get("empty_dir", "frames/empty"))
    def abs_path(key, default):
        p = Path(raw.get(key, default))
        return p if p.is_absolute() else ROOT / p

    return Config(int(raw.get("port", 3278)), empty_dir if empty_dir.is_absolute() else ROOT / empty_dir, cams, path,
                  abs_path("debug_dir", "frames/live/debug"), abs_path("journal", "frames/live/journal.jsonl"),
                  int(raw.get("debug_sample", 5)))
