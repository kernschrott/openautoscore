"""Dienst nach poc_backend.md: WebSocket /api/v1/stream (Push), POST /api/v1/board/reset, GET /api/v1/health.

Start:  python -m openautoscore.service [--port 3278] [--source live|replay] [--realtime]
  live    liest /dev/video20-22 (v4l2loopback bzw. echte Kameras)
  replay  spielt die Videos aus truth.json["clip_dir"] in Endlosschleife ab (--realtime: im Takt, sonst so schnell wie moeglich)"""
import argparse
import asyncio
import collections
import json
import logging
import threading
import time
from pathlib import Path

import cv2
from aiohttp import WSMsgType, web

from . import calib, config
from .debug_overlay import draw_debug
from .tracker import Tracker

ROOT = Path(__file__).resolve().parent.parent
STEP = 3  # jedes 3. Bild = 10 Hz
CAMERA_STALE_S = 4.0  # so lange ohne gutes Bild gilt eine Kamera als ausgefallen
log = logging.getLogger("openautoscore")


def frame_source(cfg, source, realtime, health=None):
    """Generator: alle 100 ms {cam: Bild}. `health` (optional) bekommt je Kamera die Zeit (monotonic) des letzten
    guten Bildes: auch wenn read() im Treiber haengt, wird die Zeitmarke dadurch veraltet und der Ausfall sichtbar."""
    if source == "live":
        caps = {c: config.open_camera(cam.device) for c, cam in cfg.cameras.items()}
        for c, cap in caps.items():
            if not cap.isOpened():
                raise RuntimeError(f"Kamera {cfg.cameras[c].name} ({cfg.cameras[c].device}) nicht lesbar - belegt ein anderes Programm die Kamera? "
                                   "Oder teilen sich mehrere Kameras einen USB-Anschluss oder Hub? Dann jede Kamera direkt an einen "
                                   "eigenen Port stecken, moeglichst an verschiedene USB-Controller (nicht alle an denselben Hub).")
        n = fails = 0
        try:
            while True:
                frames = {c: cap.read()[1] for c, cap in caps.items()}  # blockiert im Kameratakt (30 fps)
                if health is not None:
                    now = time.monotonic()
                    health.update({c: now for c, f in frames.items() if f is not None})
                missing = [cfg.cameras[c].name for c, f in frames.items() if f is None]
                fails = fails + 1 if missing else 0
                if fails >= 30:  # sonst laeuft der Dienst still ohne Bilder weiter (z.B. Kamera von anderem Prozess belegt)
                    raise RuntimeError(f"Keine Bilder von {', '.join(missing)} - Kamera belegt oder abgezogen?")
                n += 1
                if n % STEP == 0 and not missing:
                    yield frames
        finally:
            for cap in caps.values():
                cap.release()
    else:
        truth = json.loads((ROOT / "frames/truth.json").read_text())
        paths = {c: Path(truth["clip_dir"]) / truth["clips"][str(c)] for c in cfg.ids}
        while True:  # Endlosschleife wie der Simulator
            caps = {c: cv2.VideoCapture(str(p)) for c, p in paths.items()}
            n = 0
            while True:
                t0 = time.monotonic()
                frames = {c: cap.read()[1] for c, cap in caps.items()}
                if any(f is None for f in frames.values()):
                    break
                n += 1
                if n % STEP == 0:
                    yield frames
                if realtime:
                    time.sleep(max(0.0, 1 / 30 - (time.monotonic() - t0)))


class Service:
    def __init__(self, cfg, source, realtime, debug_dir=None, journal=None):
        self.cfg, self.source, self.realtime = cfg, source, realtime
        # Kommandozeile (--debug-dir/--journal): alle Bilder sofort schreiben (wie bisher). Browser-Schalter: nur
        # Bilder korrigierter Darts (lazy) plus Stichprobe, Pfade aus config.toml.
        self.debug_mode = "eager" if debug_dir else "journal" if journal else "off"  # | "lazy" (Browser-Schalter)
        self.debug_dir = Path(debug_dir) if debug_dir else cfg.debug_dir
        self.journal = Path(journal) if journal else cfg.journal
        self.clients = set()
        self.tracker = None
        self.error = None  # warum es keinen Tracker gibt (Referenzbilder fehlen, Kalibrierung fehlgeschlagen)
        self.empty = self.H = self.report = None
        self.rotation = {}
        self.latest = {}  # {cam: letztes Bild} fuer die Vorschau
        self.loop = None
        self.lock = threading.Lock()  # tracker wird vom Lesethread und von /api/v1/board/reset benutzt
        self.stop = threading.Event()
        self.messages = collections.deque(maxlen=100)  # Diagnose-Meldungen fuer das Frontend (Debug-Modus)
        self.msg_id = 0
        self.msg_lock = threading.Lock()
        self.restart = threading.Event()  # Lesethread beenden, damit er mit neuen Kameras neu gestartet werden kann
        self.thread = None
        self.pipeline_error = None
        self.health = {}  # {cam: Zeit des letzten guten Bildes}
        self.pipeline_start = time.monotonic()

    def build_tracker(self):
        """Kalibrieren und Tracker bauen. Scheitert das (z.B. fehlende Referenzbilder), laeuft der Dienst weiter
        ohne Tracker: Vorschau und Kalibrier-Endpunkte bleiben nutzbar, bis neu kalibriert wird."""
        info = {}  # {id: Kennzahlen}, auch bei Fehlschlag teilweise gefuellt (Drehung je Kamera fuer das Frontend)
        try:
            empty = self.cfg.load_empty()
            H = self.cfg.calibrate_all(empty, info=info)
            self.tracker = Tracker(empty, H)
            self.apply_debug()
            self.empty, self.H, self.error = empty, H, None
            self.report = self.cfg.calibration_report(empty, H, info)
            for i, r in self.report.items():
                if not r["ok"]:
                    log.warning("Kalibrierung Kamera %s unsicher: %s", i, r)
        except Exception as e:  # noqa: BLE001 - jede Ursache soll in der Oberflaeche erscheinen
            log.warning("Keine Kalibrierung: %s", e)
            self.tracker, self.empty, self.H, self.report, self.error = None, None, None, None, str(e)
        self.rotation = {i: r.get("rotation") for i, r in info.items()}  # auto, click, missing, click_bad

    def add_message(self, level, text):
        with self.msg_lock:
            self.msg_id += 1
            self.messages.append({"id": self.msg_id, "time": time.strftime("%H:%M:%S"), "level": level, "text": text})

    def apply_debug(self):
        t = self.tracker
        if t is None:
            return
        mode = self.debug_mode
        t.journal = None if mode == "off" else self.journal
        t.debug_dir = self.debug_dir if mode in ("eager", "lazy") else None
        t.lazy_images = mode == "lazy"
        t.sample = self.cfg.debug_sample if mode == "lazy" else 0
        t.diag_messages = mode != "off"
        t.names = {c.id: c.name for c in self.cfg.cameras.values()}

    def rebuild(self):
        with self.lock:  # calib.BOARD ist modulweit, push() darf nicht gleichzeitig rechnen
            self.build_tracker()

    # --- Senden ---
    async def broadcast(self, data):
        msg = json.dumps({"type": "state", "data": data})
        for ws in list(self.clients):
            try:
                await ws.send_str(msg)
            except ConnectionError:
                self.clients.discard(ws)

    def emit(self, data):
        asyncio.run_coroutine_threadsafe(self.broadcast(data), self.loop)

    # --- Erkennung im eigenen Thread (blockierendes Kameralesen) ---
    def start_pipeline(self):
        self.pipeline_error = None
        self.health = {}
        self.pipeline_start = time.monotonic()
        self.thread = threading.Thread(target=self.run_pipeline, daemon=True)
        self.thread.start()

    def restart_pipeline(self):
        """Kameras freigeben und mit der aktuellen Konfiguration neu oeffnen (laeuft im Thread, blockiert)."""
        self.restart.set()
        try:
            if self.thread is not None:
                self.thread.join(8)
                if self.thread.is_alive():
                    raise RuntimeError("Der alte Lesethread laeuft noch (Kamera haengt?) - Dienst neu starten")
        finally:
            self.restart.clear()
        self.latest = {}
        self.start_pipeline()
        with self.lock:
            st = self.tracker.reset() | {"event": "Restarted"} if self.tracker else None
        self.emit(st or {"status": "Starting", "numThrows": 0, "throws": [], "running": True, "event": "Starting"})

    def run_pipeline(self):
        source = frame_source(self.cfg, self.source, self.realtime, self.health)
        try:
            for frames in source:
                if self.stop.is_set() or self.restart.is_set():
                    break
                self.latest = frames
                with self.lock:
                    states = self.tracker.push(frames) if self.tracker else []
                    notes = self.tracker.pop_messages() if self.tracker else []
                for level, text in notes:
                    self.add_message(level, text)
                for st in states:
                    log.info("%s n=%d %s %s", st["status"], st["numThrows"], st["event"],
                             [t["segment"]["name"] for t in st["throws"]])
                    self.emit(st)
        except Exception as e:
            log.exception("Erkennung abgebrochen")
            self.pipeline_error = str(e)
            self.emit({"status": "Stopped", "numThrows": 0, "throws": [], "running": False, "event": "Stopped"})
        finally:
            source.close()  # gibt die Kameras frei

    # --- HTTP/WS ---
    async def events(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.clients.add(ws)
        try:
            async for msg in ws:  # Server -> Client; eingehende Nachrichten werden ignoriert
                if msg.type == WSMsgType.ERROR:
                    break
        finally:
            self.clients.discard(ws)
        return ws

    async def reset(self, request):
        with self.lock:
            if self.tracker is None:
                return web.json_response({"ok": False, "error": self.error or "nicht kalibriert"}, status=409)
            st = self.tracker.reset() | {"event": "Manual reset"}
        await self.broadcast(st)
        return web.json_response({"ok": True})

    async def ping(self, request):
        return web.json_response({"ok": True})

    # --- Kalibrierung im Browser (/api/v1/calibration) ---
    def cam_id(self, request):
        try:
            cid = int(request.match_info["id"])
        except ValueError:
            raise web.HTTPNotFound()
        if cid not in self.cfg.cameras:
            raise web.HTTPNotFound()
        return cid

    @staticmethod
    def jpeg(img):
        return web.Response(body=cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes(),
                            content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    def camera_alive(self, cid):
        """Liefert die Kamera aktuell Bilder? Nur live pruefbar; beim Start gilt eine Schonfrist."""
        if self.source != "live":
            return True
        if not (self.thread and self.thread.is_alive()):
            return False
        return time.monotonic() - self.health.get(cid, self.pipeline_start) < CAMERA_STALE_S

    async def calib_status(self, request):
        cams = [{"id": c.id, "name": c.name, "label20": list(c.label20) if c.label20 else None, "hasEmpty": self.cfg.empty_path(c.id).exists(),
                 "device": c.device, "report": (self.report or {}).get(c.id),
                 "rotation": self.rotation.get(c.id), "alive": self.camera_alive(c.id)} for c in self.cfg.cameras.values()]
        devices = config.list_devices([c.device for c in self.cfg.cameras.values()])
        return web.json_response({"calibrated": self.tracker is not None, "error": self.error, "cameras": cams,
                                  "devices": devices, "source": self.source,
                                  "pipelineError": None if self.thread and self.thread.is_alive() else self.pipeline_error,
                                  "board": calib.BOARD if self.tracker else None,
                                  "width": config.WIDTH, "height": config.HEIGHT})

    async def calib_snapshot(self, request):
        frame = self.latest.get(self.cam_id(request))
        if frame is None:
            raise web.HTTPServiceUnavailable(text="noch kein Bild von der Kamera")
        return self.jpeg(frame)

    async def calib_preview(self, request):
        cid = self.cam_id(request)
        resp = web.StreamResponse(headers={"Content-Type": "multipart/x-mixed-replace; boundary=frame",
                                           "Cache-Control": "no-store"})
        await resp.prepare(request)
        try:
            while not self.stop.is_set():
                frame = self.latest.get(cid)
                if frame is not None:
                    data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
                    await resp.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%s\r\n"
                                     % (len(data), data))
                await asyncio.sleep(0.2)
        except (ConnectionResetError, ConnectionError):
            pass
        return resp

    async def calib_empty(self, request):
        img = cv2.imread(str(self.cfg.empty_path(self.cam_id(request))))
        if img is None:
            raise web.HTTPNotFound(text="Referenzbild fehlt")
        return self.jpeg(img)

    async def calib_overlay(self, request):
        cid = self.cam_id(request)
        if self.tracker is None:
            raise web.HTTPConflict(text=self.error or "nicht kalibriert")
        img = self.empty[cid]
        if request.query.get("live"):
            # Overlay auf dem aktuellen Kamerabild: zeigt, ob die Kalibrierung noch zur Lage von Kamera und Board passt
            img = self.latest.get(cid)
            if img is None:
                raise web.HTTPServiceUnavailable(text="noch kein Bild von der Kamera")
        return self.jpeg(calib.draw_overlay(img, self.H[cid]))

    async def calib_blobs(self, request):
        """Diagnose: gefundene gruene Bloecke im Referenzbild (auch ohne gelungene Kalibrierung)."""
        cid = self.cam_id(request)
        img = cv2.imread(str(self.cfg.empty_path(cid)))
        if img is None:
            raise web.HTTPNotFound(text="Referenzbild fehlt")
        return self.jpeg(calib.draw_blobs(img, self.cfg.cameras[cid].label20))

    async def calib_probe(self, request):
        """Pruefklick: welches Feld liegt nach der Kalibrierung an Bildpunkt (x, y)? Bildkoordinaten des Referenzbilds."""
        cid = self.cam_id(request)
        if self.tracker is None:
            raise web.HTTPConflict(text=self.error or "nicht kalibriert")
        try:
            xy = (float(request.query["x"]), float(request.query["y"]))
        except (KeyError, ValueError):
            raise web.HTTPBadRequest(text="x und y (Bildpunkt) erwartet")
        p = calib.to_board(self.H[cid], xy)
        coords, seg = calib.segment_info(p)
        return web.json_response({"segment": seg["name"], "radius_mm": round(float((p[0] ** 2 + p[1] ** 2) ** 0.5), 1), "coords": coords})

    async def calib_capture(self, request):
        """Aktuelle Bilder als Referenz des leeren Boards speichern und neu kalibrieren."""
        frames = dict(self.latest)
        missing = [c.name for c in self.cfg.cameras.values() if frames.get(c.id) is None]
        if missing:
            return web.json_response({"ok": False, "error": f"Kein Bild von: {', '.join(missing)}"}, status=409)
        self.cfg.empty_dir.mkdir(parents=True, exist_ok=True)
        for cid, frame in frames.items():
            cv2.imwrite(str(self.cfg.empty_path(cid)), frame)
        await asyncio.to_thread(self.rebuild)
        return await self.calib_status(request)

    async def calib_run(self, request):
        await asyncio.to_thread(self.rebuild)
        return await self.calib_status(request)

    async def calib_device(self, request):
        """Kamera `id` auf ein anderes Geraet legen (Geraet einer anderen Kamera: beide tauschen) und Kameras neu oeffnen."""
        cid = self.cam_id(request)
        if self.source != "live":
            return web.json_response({"ok": False, "error": "Kameraauswahl gibt es nur im Live-Betrieb"}, status=409)
        try:
            device = (await request.json())["device"]
        except (ValueError, KeyError, TypeError):
            return web.json_response({"ok": False, "error": "device erwartet"}, status=400)
        known = {d["path"] for d in config.list_devices([c.device for c in self.cfg.cameras.values()])}
        if device not in known:
            return web.json_response({"ok": False, "error": "Unbekanntes Geraet"}, status=400)
        if not self.cfg.set_device(cid, device):
            return await self.calib_status(request)
        self.latest = {}
        try:
            await asyncio.to_thread(self.restart_pipeline)
        except RuntimeError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=500)
        return await self.calib_status(request)

    # --- Debug-Modus (Browser-Schalter): Journal, Bilder korrigierter Darts, Stichprobe ---
    def debug_state(self):
        return {"enabled": self.debug_mode != "off", "mode": self.debug_mode, "sample": self.cfg.debug_sample,
                "dir": str(self.debug_dir)}

    async def debug_get(self, request):
        return web.json_response(self.debug_state())

    async def debug_put(self, request):
        try:
            enabled = bool((await request.json())["enabled"])
        except (ValueError, KeyError, TypeError):
            return web.json_response({"ok": False, "error": "enabled erwartet"}, status=400)
        with self.lock:
            if enabled and self.debug_mode == "off":
                self.debug_mode = "lazy"
            elif not enabled:
                self.debug_mode = "off"
            self.apply_debug()
        return web.json_response(self.debug_state())

    async def debug_messages(self, request):
        """Diagnose-Meldungen seit `after` (Debug-Modus): {"messages": [...], "last": id, "enabled": bool}."""
        try:
            after = int(request.query.get("after", "0"))
        except ValueError:
            after = 0
        with self.msg_lock:
            last = self.msg_id
            items = [m for m in self.messages if m["id"] > after] if after <= last else list(self.messages)
        return web.json_response({"messages": items, "last": last, "enabled": self.debug_mode != "off"})

    def debug_frame(self, cid):
        """JPEG des aktuellen Kamerabilds mit Debug-Overlay (None, solange es kein Bild gibt)."""
        frame = self.latest.get(cid)
        if frame is None:
            return None
        with self.lock:
            darts, status = self.tracker.debug_snapshot() if self.tracker else ([], "nicht kalibriert")
            H = self.H[cid] if self.tracker and self.H else None
        title = f"{self.cfg.cameras[cid].name} | {status} | {len(darts)} Dart(s)"
        img = draw_debug(frame, H, darts, cid, title)
        img = cv2.resize(img, (960, 540), interpolation=cv2.INTER_AREA)
        return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()

    async def debug_live(self, request):
        """Einzelbild mit Overlay (JPEG). Das Frontend holt es der Reihe nach neu, statt einen MJPEG-Strom offen zu
        halten: ein Strom belegt eine der wenigen HTTP/1.1-Verbindungen des Browsers je Server (der Vite-Server spricht
        kein HTTP/2) und blockierte dort andere Anfragen."""
        data = await asyncio.to_thread(self.debug_frame, self.cam_id(request))
        if data is None:
            raise web.HTTPServiceUnavailable(text="noch kein Bild von der Kamera")
        return web.Response(body=data, content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def debug_keep(self, request):
        """Bilder des Darts `ref` sichern (vom Scoreboard bei einer Korrektur aufgerufen)."""
        try:
            ref = str((await request.json())["ref"])
        except (ValueError, KeyError, TypeError):
            return web.json_response({"ok": False, "error": "ref erwartet"}, status=400)
        with self.lock:
            kept = self.tracker.keep(ref) if self.tracker else []
        return web.json_response({"ok": True, "debug": self.debug_mode != "off", "kept": kept})

    async def calib_label20(self, request):
        cid = self.cam_id(request)
        try:
            body = await request.json()
            x, y = float(body["x"]), float(body["y"])
        except (ValueError, KeyError, TypeError):
            return web.json_response({"ok": False, "error": "x und y erwartet"}, status=400)
        if not (0 <= x < config.WIDTH and 0 <= y < config.HEIGHT):
            return web.json_response({"ok": False, "error": "Punkt liegt ausserhalb des Bildes"}, status=400)
        self.cfg.set_label20(cid, (x, y))
        await asyncio.to_thread(self.rebuild)
        return await self.calib_status(request)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None, help="Pfad zu config.toml (sonst OPENAUTOSCORE_CONFIG oder ./config.toml)")
    ap.add_argument("--port", type=int, default=None, help="Standard: port aus config.toml")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--source", choices=("live", "replay"), default="live")
    ap.add_argument("--realtime", action="store_true", help="replay im Takt der Videos")
    ap.add_argument("--debug-dir", default=None, help="je erkannter Dartspitze und Kamera ein Vorher/Nachher-Bild hier ablegen")
    ap.add_argument("--journal", default=None, help="je Aufnahme eine JSON-Zeile anhaengen (fuer scripts/corrections.py)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    cfg = config.load(args.config)
    svc = Service(cfg, args.source, args.realtime, args.debug_dir, args.journal)
    svc.build_tracker()
    app = web.Application()
    app.add_routes([web.get("/api/v1/stream", svc.events), web.post("/api/v1/board/reset", svc.reset),
                    web.get("/api/v1/health", svc.ping),
                    web.get("/api/v1/calibration/status", svc.calib_status), web.post("/api/v1/calibration/capture", svc.calib_capture),
                    web.post("/api/v1/calibration/run", svc.calib_run),
                    web.get("/api/v1/calibration/cameras/{id}/preview.mjpg", svc.calib_preview),
                    web.get("/api/v1/calibration/cameras/{id}/snapshot.jpg", svc.calib_snapshot),
                    web.get("/api/v1/calibration/cameras/{id}/empty.jpg", svc.calib_empty),
                    web.get("/api/v1/calibration/cameras/{id}/overlay.jpg", svc.calib_overlay),
                    web.get("/api/v1/calibration/cameras/{id}/blobs.jpg", svc.calib_blobs),
                    web.get("/api/v1/calibration/cameras/{id}/probe", svc.calib_probe),
                    web.put("/api/v1/calibration/cameras/{id}/label20", svc.calib_label20),
                    web.put("/api/v1/calibration/cameras/{id}/device", svc.calib_device),
                    web.get("/api/v1/debug", svc.debug_get), web.put("/api/v1/debug", svc.debug_put),
                    web.post("/api/v1/debug/keep", svc.debug_keep),
                    web.get("/api/v1/debug/messages", svc.debug_messages),
                    web.get("/api/v1/debug/cameras/{id}/live.jpg", svc.debug_live)])

    async def on_start(app):
        svc.loop = asyncio.get_running_loop()
        svc.start_pipeline()

    async def on_stop(app):
        svc.stop.set()
        # Lesethread auslaufen lassen, damit die Kameras freigegeben werden (sonst Abbruch mitten in cap.read())
        await asyncio.to_thread(svc.thread.join, 3)
        for st in ({"status": "Stopping", "event": "Stopping"}, {"status": "Stopped", "event": "Stopped"}):
            await svc.broadcast({**st, "numThrows": 0, "throws": [], "running": False})
        for ws in list(svc.clients):  # sonst wartet das Beenden auf jeden verbundenen Client
            await ws.close()

    app.on_startup.append(on_start)
    app.on_shutdown.append(on_stop)
    web.run_app(app, host=args.host, port=args.port or cfg.port)


if __name__ == "__main__":
    main()
