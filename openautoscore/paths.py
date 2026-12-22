"""Speicherorte: im Repo wie bisher der Projektordner, als Windows-Programm (PyInstaller) %LOCALAPPDATA%\\openautoscore.
Das installierte Programm liegt unter Programme und ist nicht beschreibbar; Config, Referenzbilder, Journal und DB
liegen deshalb im Benutzerordner."""
import os
import shutil
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
# Programmdateien (Vorlagen, gebautes Frontend): im Repo der Projektordner, gebaut der Entpackordner
APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _data_dir():
    if not FROZEN:
        return Path(__file__).resolve().parent.parent
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "openautoscore"


DATA_DIR = _data_dir()


def prepare_user_data():
    """Datenordner und Config beim ersten Start anlegen (Config aus packaging/config.default.toml) und die Umgebung
    fuer das Scoreboard-Backend setzen (DB, Korrekturen, Config). Im Repo-Betrieb aendert das nichts. Gibt den Pfad
    der Config zurueck."""
    if not FROZEN:
        return DATA_DIR / "config.toml"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cfg = DATA_DIR / "config.toml"
    if not cfg.exists():
        shutil.copyfile(APP_DIR / "packaging" / "config.default.toml", cfg)
    os.environ.setdefault("OPENAUTOSCORE_CONFIG", str(cfg))
    os.environ.setdefault("SCOREBOARD_DB_PATH", str(DATA_DIR / "scoreboard.db"))
    os.environ.setdefault("SCOREBOARD_CORRECTIONS_PATH", str(DATA_DIR / "frames" / "live" / "corrections.jsonl"))
    (DATA_DIR / "frames" / "live").mkdir(parents=True, exist_ok=True)
    return cfg
