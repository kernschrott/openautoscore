#!/usr/bin/env bash
# Startet Backend + Frontend gegen ein echtes Board (ohne Mock-Server).
# Nutzung: ./start.sh <IP-des-Boards> [Port]
#   z.B.  ./start.sh 192.0.2.10

set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <ws-ip> [ws-port=3278]" >&2
  exit 1
fi

WS_IP="$1"
WS_PORT="${2:-3278}"
ROOT="$(cd "$(dirname "$0")" && pwd)"

export BOARD_WS_URL="ws://${WS_IP}:${WS_PORT}/api/v1/stream"
echo "Board-WS: $BOARD_WS_URL"

cd "$ROOT"

# --- Erststart: Python-Umgebung und Abhängigkeiten einrichten ---------------
if [ ! -f .venv/bin/activate ]; then
  echo "Lege Python-Umgebung (.venv) an ..."
  if ! python3 -m venv .venv; then
    rm -rf .venv
    echo "Fehler: 'python3 -m venv' fehlgeschlagen. Unter Ubuntu/Debian: sudo apt install python3-venv python3-pip" >&2
    exit 1
  fi
fi
source .venv/bin/activate
if ! python -c 'import sys' 2>/dev/null; then
  echo "Fehler: .venv ist defekt (z.B. von einem anderen System kopiert). Bitte .venv löschen und ./start.sh erneut starten." >&2
  exit 1
fi
# Nur installieren, wenn noch nie geschehen oder requirements.txt neuer ist
if [ ! -f .venv/.deps-installed ] || [ backend/requirements.txt -nt .venv/.deps-installed ]; then
  echo "Installiere Python-Abhängigkeiten ..."
  python -m pip install -q -r backend/requirements.txt
  touch .venv/.deps-installed
fi

# --- Erststart: Frontend-Abhängigkeiten --------------------------------------
if ! command -v npm >/dev/null 2>&1; then
  echo "Fehler: npm nicht gefunden. Unter Ubuntu/Debian: sudo apt install nodejs npm" >&2
  exit 1
fi
# Vite 8 braucht Node >= 20.19 bzw. >= 22.12 (ältere Versionen scheitern mit
# "does not provide an export named 'styleText'"). Ubuntus Standard-Node ist älter.
NODE_VERSION="$(node -p 'process.versions.node')"
NODE_MAJOR="${NODE_VERSION%%.*}"
NODE_MINOR="$(echo "$NODE_VERSION" | cut -d. -f2)"
if ! { [ "$NODE_MAJOR" -ge 23 ] || { [ "$NODE_MAJOR" -eq 22 ] && [ "$NODE_MINOR" -ge 12 ]; } || { [ "$NODE_MAJOR" -eq 20 ] && [ "$NODE_MINOR" -ge 19 ]; }; }; then
  echo "Fehler: Node $NODE_VERSION ist zu alt - das Frontend (Vite 8) braucht Node >= 20.19 oder >= 22.12." >&2
  echo "Ubuntu/Debian, z.B. über NodeSource:" >&2
  echo "  curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs" >&2
  echo "Alternativ mit nvm: nvm install 22" >&2
  exit 1
fi
# node_modules neu aufbauen, wenn es fehlt oder mit einer anderen Node-Version
# installiert wurde: npm überspringt sonst nicht passende optionale Pakete
# (z.B. das native rolldown-Binding) und Vite startet nach einem Node-Update nie.
NODE_MARKER=frontend/node_modules/.node-version
if [ ! -d frontend/node_modules ] || [ "$(cat "$NODE_MARKER" 2>/dev/null)" != "$NODE_VERSION" ]; then
  echo "Installiere Frontend-Abhängigkeiten (npm install, Node $NODE_VERSION) ..."
  rm -rf frontend/node_modules
  (cd frontend && npm install)
  echo "$NODE_VERSION" > "$NODE_MARKER"
fi

# Backend-Port: Standard 8000, per BACKEND_PORT überschreibbar. Ist er belegt
# (z.B. von einer anderen App), wird der nächste freie genommen - sonst startet
# das Backend nicht, und das Frontend bleibt bei "Lade Spielstand ..." hängen,
# weil Vite an ein fremdes Backend weiterleitet.
port_free() {
  python -c 'import socket, sys; s = socket.socket(); s.bind(("127.0.0.1", int(sys.argv[1])))' "$1" 2>/dev/null
}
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
export BACKEND_PORT
echo "Backend: 127.0.0.1:${BACKEND_PORT}"

# Beim Beenden (Ctrl+C) beide Prozesse mitnehmen
trap 'kill 0' EXIT INT TERM

LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}' || true)"
[ -n "$LAN_IP" ] && echo "Frontend im Netzwerk: http://${LAN_IP}:5173"

# Backend bleibt auf localhost (Vite leitet /api und /ws per Proxy dorthin),
# nur das Frontend lauscht auf allen Interfaces.
python -m uvicorn backend.app:app --reload --host 127.0.0.1 --port "$BACKEND_PORT" &
(cd frontend && npm run dev -- --host 0.0.0.0) &

wait
