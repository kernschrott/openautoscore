"""Startprogramm des Windows-Installers (auch im Repo nutzbar: python packaging/launcher.py).

Ohne Argument: startet Erkennungsdienst und Scoreboard als zwei Unterprozesse dieses Programms, startet sie bei einem
Absturz neu, oeffnet den Browser und zeigt ein Tray-Icon ("Oeffnen", "Beenden").
  --demo   statt der Kameras der Mock-Server (Wuerfe werden simuliert), zum Ausprobieren ohne Hardware
  --lan    im Netzwerk erreichbar (Tablet/Handy); sonst nur auf diesem PC
Intern: `launcher service` / `launcher backend` / `launcher mock` sind die Unterprozesse."""
import argparse
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(REPO))
from openautoscore import paths  # noqa: E402

SCOREBOARD = paths.APP_DIR / "scoreboard"
sys.path.insert(0, str(SCOREBOARD))  # Pakete `backend` und Modul `mock_server`


def free_port(preferred, host="127.0.0.1"):
    """preferred, sonst der naechste freie Port."""
    for port in range(preferred, preferred + 50):
        with socket.socket() as s:
            if s.connect_ex((host, port)) != 0:
                return port
    raise RuntimeError(f"Kein freier Port ab {preferred}")


# --- Unterprozesse -------------------------------------------------------------------------------------------
def run_service(argv):
    from openautoscore import service
    sys.argv = ["service"] + argv
    service.main()


def run_backend(argv):
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args(argv)
    from backend.app import app  # nach dem Setzen der Umgebung importieren (DB-Pfad wird beim Import gelesen)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


def run_mock(argv):
    import asyncio
    import mock_server
    sys.argv = ["mock_server"] + argv
    try:
        asyncio.run(mock_server.main())
    except KeyboardInterrupt:
        pass


def run_kameratest(argv):
    """Diagnose: jede Kamera mit beiden Backends und Formaten probieren, danach alle gleichzeitig (USB-Bandbreite).
    Ergebnis und je ein Bild in %LOCALAPPDATA%\\openautoscore\\kameratest (die Textdatei oeffnet sich)."""
    import traceback
    import cv2
    from openautoscore import config
    out = paths.DATA_DIR / "kameratest"
    out.mkdir(parents=True, exist_ok=True)
    lines = []
    backends = (("DirectShow", cv2.CAP_DSHOW), ("MediaFoundation", cv2.CAP_MSMF))

    def grab(cap, n=5):
        frame = None
        for _ in range(n):  # die ersten Bilder sind oft schwarz
            ok, f = cap.read()
            if ok:
                frame = f
        return frame

    try:
        names = config._win_names()
        lines.append(f"Kameras laut DirectShow (pygrabber): {names or 'KEINE (pygrabber fehlt oder keine Kamera)'}")
        count = max(len(names), 3)
        for i in range(count):
            for bname, backend in backends:
                for fname, forced in (("MJPG 1280x720", True), ("Standardformat", False)):
                    cap = config.win_capture(i, backend) if forced else cv2.VideoCapture(i, backend)
                    frame = grab(cap) if cap.isOpened() else None
                    state = "geoeffnet" if cap.isOpened() else "NICHT geoeffnet"
                    if frame is not None:
                        cv2.imwrite(str(out / f"kamera{i}_{bname}_{fname.split()[0]}.jpg"), frame)
                        state += f", Bild {frame.shape[1]}x{frame.shape[0]}, Helligkeit {frame.mean():.0f}"
                    elif cap.isOpened():
                        state += ", KEIN Bild"
                    lines.append(f"Kamera {i} | {bname:15} | {fname:14} | {state}")
                    cap.release()
        # Mehrere gleichzeitig (nur DirectShow, Media Foundation oeffnet nichts): wer geoeffnet ist, wer Bilder liefert und in
        # welcher Groesse; in verschiedenen Reihenfolgen und als Paare. Zeigt, ob "die erste gewinnt" oder eine bestimmte Kamera.
        def together(order, size):
            caps = {}
            for i in order:
                caps[i] = config.win_capture(i, cv2.CAP_DSHOW, *size)
            got = {i: 0 for i in order}
            for _ in range(30):
                for i, cap in caps.items():
                    if cap.isOpened() and cap.read()[0]:
                        got[i] += 1
            info = ", ".join(f"Kamera {i}: {'offen' if caps[i].isOpened() else 'ZU'} "
                             f"{int(caps[i].get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(caps[i].get(cv2.CAP_PROP_FRAME_HEIGHT))} "
                             f"{got[i]}/30 Bilder" for i in order)
            lines.append(f"Gleichzeitig {list(order)} MJPG {size[0]}x{size[1]}: {info}")
            for cap in caps.values():
                cap.release()

        orders = [tuple(range(count)), tuple(reversed(range(count)))]
        orders += [(a, b) for a in range(count) for b in range(a + 1, count)]
        for order in orders:
            for size in ((1280, 720), (640, 480)):
                together(order, size)

        # Bildrate: alle Kameras gleichzeitig 10 s offen halten und die gelieferten Bilder pro Sekunde messen. Die Rate wird
        # nicht per set() vorgegeben: das schaltet DirectShow auf unkomprimiertes YUY2 um und belegt den USB-Bus (siehe
        # config.win_capture). Die Uhrzeit steht im Protokoll, damit sich am Host die USB-Einstellung danebenlegen laesst.
        def fps_run(hold=10):
            lines.append(f"{time.strftime('%H:%M:%S')} Bildrate: Start")
            caps = [config.win_capture(i, cv2.CAP_DSHOW) for i in range(count)]
            got = [0] * count
            t0 = time.time()
            while time.time() - t0 < hold:
                for i, cap in enumerate(caps):
                    if cap.isOpened() and cap.read()[0]:
                        got[i] += 1
            dt = time.time() - t0
            info = ", ".join(f"Kamera {i}: {'offen' if caps[i].isOpened() else 'ZU'} gemessen {got[i] / dt:.1f} fps"
                             for i in range(count))
            lines.append(f"{time.strftime('%H:%M:%S')} Bildrate: {info}")
            for cap in caps:
                cap.release()

        fps_run()
    except Exception:  # noqa: BLE001 - alles soll in der Datei landen
        lines.append(traceback.format_exc())
    report = out / "kameratest.txt"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if hasattr(os, "startfile"):
        os.startfile(report)
    else:
        print("\n".join(lines))


CHILDREN = {"service": run_service, "backend": run_backend, "mock": run_mock, "kameratest": run_kameratest}


class Child:
    """Unterprozess mit Neustart bei Absturz (z.B. Kamera abgezogen)."""

    def __init__(self, name, args, env):
        self.name, self.args, self.env = name, args, env
        self.proc = None
        self.stopping = False
        self.starts = []

    def command(self):
        exe = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
        return exe + [self.name] + self.args

    def run(self):
        while not self.stopping:
            self.proc = subprocess.Popen(self.command(), env=self.env,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.starts.append(time.time())
            self.proc.wait()
            if self.stopping:
                return
            self.starts = [t for t in self.starts if time.time() - t < 60]
            time.sleep(2 if len(self.starts) < 5 else 15)  # nicht im Kreis drehen, wenn es dauerhaft scheitert

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self.stopping = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def wait_for(port, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.3)
    return False


def tray(url):
    """Tray-Icon; ohne pystray/Pillow (oder ohne Desktop) laeuft das Programm in der Konsole bis Strg+C."""
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        print(f"openautoscore laeuft: {url}   (Strg+C beendet)")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return
    icon_file = paths.APP_DIR / "logos" / "pyinstaller" / "app.png"
    try:
        img = Image.open(icon_file)
    except OSError:
        img = Image.new("RGB", (64, 64), "#0b1e3f")
        d = ImageDraw.Draw(img)
        for r, c in ((28, "#e8e8e8"), (20, "#c0392b"), (12, "#e8e8e8"), (5, "#27ae60")):
            d.ellipse((32 - r, 32 - r, 32 + r, 32 + r), fill=c)
    menu = pystray.Menu(pystray.MenuItem("Oeffnen", lambda: webbrowser.open(url), default=True),
                        pystray.MenuItem("Beenden", lambda icon: icon.stop()))
    pystray.Icon("openautoscore", img, "openautoscore", menu).run()


def on_sigterm(*_):
    raise KeyboardInterrupt  # wie Strg+C: tray() endet, danach werden die Unterprozesse beendet


def redirect_output():
    """Ohne Konsolenfenster (PyInstaller, console=False) gibt es kein stdout/stderr, daran scheitern uvicorn und die
    Logs: in eine Datei umleiten (hilft auch bei der Fehlersuche)."""
    if sys.stdout is None or sys.stderr is None:
        paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
        log = open(paths.DATA_DIR / "openautoscore.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def main():
    redirect_output()
    if len(sys.argv) > 1 and sys.argv[1] in CHILDREN:
        CHILDREN[sys.argv[1]](sys.argv[2:])
        return
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--lan", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    signal.signal(signal.SIGTERM, on_sigterm)
    cfg_path = paths.prepare_user_data()
    from openautoscore import config
    cfg = config.load(cfg_path)
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    board_port = free_port(cfg.port)
    web_port = free_port(8000)
    dist = SCOREBOARD / "frontend" / "dist"
    env = dict(os.environ, SCOREBOARD_STATIC_DIR=str(dist), PYTHONUNBUFFERED="1",
               BOARD_WS_URL=f"ws://127.0.0.1:{board_port}/api/v1/stream", OPENAUTOSCORE_CONFIG=str(cfg_path))
    if args.demo:
        board = Child("mock", ["--host", "127.0.0.1", "--port", str(board_port), "--demo"], env)
    else:
        board = Child("service", ["--host", host if args.lan else "127.0.0.1", "--port", str(board_port),
                                  "--source", "live"], env)
    backend = Child("backend", ["--host", host, "--port", str(web_port)], env)
    for c in (board, backend):
        c.start()

    url = f"http://127.0.0.1:{web_port}/"
    if wait_for(web_port) and not args.no_browser:
        webbrowser.open(url)
    try:
        tray(url)
    finally:
        for c in (backend, board):
            c.stop()


if __name__ == "__main__":
    main()
