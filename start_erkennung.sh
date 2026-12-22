#!/usr/bin/env bash
# Startet nur die Erkennung als eigenstaendigen Dienst (WebSocket /api/v1/stream + HTTP-API, Port aus config.toml)
# mit den Kameras aus config.toml, ohne Scoreboard und Frontend. Fuer eigene Konsumenten (z.B. CLI-Anzeige).
# Nutzung: ./start_erkennung.sh [live|replay] [weitere Optionen des Dienstes, z.B. --port 3181 --host 127.0.0.1]
#   (Standard: live). Vorher: andere Kamera-Programme beenden und einmal scripts/setup_cameras.py ausfuehren.

set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
SOURCE="${1:-live}"
[ $# -gt 0 ] && shift

if [ ! -x .venv/bin/python ]; then
  echo "Lege Python-Umgebung (.venv) an ..."
  python3 -m venv .venv
fi
# Nur installieren, wenn noch nie geschehen oder requirements.txt neuer ist
if [ ! -f .venv/.deps-installed ] || [ requirements.txt -nt .venv/.deps-installed ]; then
  echo "Installiere Python-Abhaengigkeiten ..."
  .venv/bin/python -m pip install -q -r requirements.txt
  touch .venv/.deps-installed
fi

if [ "$SOURCE" = "live" ]; then
  PYTHONPATH=. .venv/bin/python scripts/setup_cameras.py --list
fi

echo "Starte openautoscore ($SOURCE). In scoreboard: BOARD_WS_URL=ws://<dieser-rechner>:<port>/api/v1/stream"
if [ "$SOURCE" = "replay" ]; then
  exec env PYTHONPATH=. .venv/bin/python -m openautoscore.service --source replay --realtime "$@"
fi
exec env PYTHONPATH=. .venv/bin/python -m openautoscore.service --source live "$@"
