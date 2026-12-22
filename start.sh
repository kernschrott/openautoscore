#!/usr/bin/env bash
# Startet alles zusammen: Erkennung (openautoscore), Scoreboard-Backend und Frontend.
# Nutzung: ./start.sh [live|replay|mock [Optionen]]     (Standard: live)
#   mock: statt der Erkennung scoreboard/mock_server.py (Frontend-Entwicklung ohne Kameras); weitere Optionen
#         gehen an den Mock, z.B. ./start.sh mock --game 501 --players 2 --skill pro
#         Wuerfe von Hand: im selben Terminal tippen (t20, d16, bull, miss, takeout, reset, auto 3, help)
#   Beenden mit Ctrl+C (alle Prozesse werden mitgenommen).
#   Referenzbilder (Board leer) im Browser unter Kalibrierung aufnehmen (oder scripts/setup_cameras.py --capture);
#   andere Kamera-Programme vorher beenden.

set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
SOURCE="${1:-live}"
shift || true  # uebrige Argumente: nur fuer mock

# --- Python-Umgebung (gemeinsam fuer Erkennung und Scoreboard-Backend) ------
if [ ! -x .venv/bin/python ]; then
  echo "Lege Python-Umgebung (.venv) an ..."
  python3 -m venv .venv
fi
.venv/bin/python -m pip --version >/dev/null 2>&1 || .venv/bin/python -m ensurepip >/dev/null
if [ ! -f .venv/.deps-installed ] || [ requirements.txt -nt .venv/.deps-installed ] || [ scoreboard/backend/requirements.txt -nt .venv/.deps-installed ]; then
  echo "Installiere Python-Abhaengigkeiten ..."
  .venv/bin/python -m pip install -q -r requirements.txt -r scoreboard/backend/requirements.txt
  touch .venv/.deps-installed
fi

# --- Frontend-Abhaengigkeiten (Vite 8 braucht Node >= 20.19 bzw. >= 22.12) ---
if ! command -v npm >/dev/null 2>&1; then
  echo "Fehler: npm nicht gefunden. Unter Ubuntu/Debian: sudo apt install nodejs npm" >&2
  exit 1
fi
NODE_VERSION="$(node -p 'process.versions.node')"
NODE_MAJOR="${NODE_VERSION%%.*}"
NODE_MINOR="$(echo "$NODE_VERSION" | cut -d. -f2)"
if ! { [ "$NODE_MAJOR" -ge 23 ] || { [ "$NODE_MAJOR" -eq 22 ] && [ "$NODE_MINOR" -ge 12 ]; } || { [ "$NODE_MAJOR" -eq 20 ] && [ "$NODE_MINOR" -ge 19 ]; }; }; then
  echo "Fehler: Node $NODE_VERSION ist zu alt (Vite 8 braucht Node >= 20.19 oder >= 22.12)." >&2
  exit 1
fi
NODE_MARKER=scoreboard/frontend/node_modules/.node-version
if [ ! -d scoreboard/frontend/node_modules ] || [ "$(command cat "$NODE_MARKER" 2>/dev/null)" != "$NODE_VERSION" ]; then
  echo "Installiere Frontend-Abhaengigkeiten (npm install, Node $NODE_VERSION) ..."
  rm -rf scoreboard/frontend/node_modules
  (cd scoreboard/frontend && npm install)
  echo "$NODE_VERSION" > "$NODE_MARKER"
fi

# --- Ports -------------------------------------------------------------------
port_free() {
  # SO_REUSEADDR wie bei den Diensten (aiohttp/uvicorn): sonst meldet der Test nach Ctrl+C "belegt", solange noch
  # TIME_WAIT-Verbindungen des gerade beendeten Dienstes offen sind (rund 60 s), obwohl er starten koennte.
  .venv/bin/python -c 'import socket, sys; s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", int(sys.argv[1])))' "$1" 2>/dev/null
}
# Port des Erkennungsdienstes aus config.toml (Standard 3278)
BOARD_PORT="$(.venv/bin/python -c 'from openautoscore.config import load; print(load().port)' 2>/dev/null || echo 3278)"
if ! port_free "$BOARD_PORT"; then
  echo "Fehler: Port $BOARD_PORT (Erkennungsdienst) ist belegt." >&2
  exit 1
fi
BACKEND_PORT="${BACKEND_PORT:-8000}"
for _ in $(seq 1 20); do
  port_free "$BACKEND_PORT" && break
  echo "Port $BACKEND_PORT ist belegt - versuche $((BACKEND_PORT + 1)) ..."
  BACKEND_PORT=$((BACKEND_PORT + 1))
done
if ! port_free "$BACKEND_PORT"; then
  echo "Fehler: Kein freier Backend-Port gefunden (zuletzt $BACKEND_PORT)." >&2
  exit 1
fi
export BACKEND_PORT BOARD_PORT
export BOARD_WS_URL="ws://127.0.0.1:${BOARD_PORT}/api/v1/stream"

# Beim Beenden (Ctrl+C) alle Prozesse mitnehmen
trap 'kill 0' EXIT INT TERM

echo "Erkennung ($SOURCE): Port $BOARD_PORT | Backend: 127.0.0.1:$BACKEND_PORT | Frontend: http://localhost:5173"
LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
[ -n "$LAN_IP" ] && echo "Frontend im Netzwerk: http://${LAN_IP}:5173"

if [ "$SOURCE" = "replay" ]; then
  env PYTHONPATH=. .venv/bin/python -m openautoscore.service --source replay --realtime &
elif [ "$SOURCE" = "mock" ]; then
  # --api nur setzen, wenn der Aufrufer es nicht selbst angibt (das Backend kann auf einen anderen Port ausweichen)
  case " $* " in *" --api "*) API_ARGS=() ;; *) API_ARGS=(--api "http://127.0.0.1:${BACKEND_PORT}") ;; esac
  # Befehle (t20, takeout, help ...) kommen vom Terminal; Hintergrundjobs haetten sonst /dev/null als stdin
  MOCK_IN=/dev/null
  [ -t 0 ] && MOCK_IN=/dev/tty
  (cd scoreboard && ../.venv/bin/python mock_server.py --port "$BOARD_PORT" "${API_ARGS[@]}" "$@" < "$MOCK_IN") &
else
  PYTHONPATH=. .venv/bin/python scripts/setup_cameras.py --list
  env PYTHONPATH=. .venv/bin/python -m openautoscore.service --source live &
fi

(cd scoreboard && ../.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port "$BACKEND_PORT") &
(cd scoreboard/frontend && npm run dev -- --host 0.0.0.0) &

wait
