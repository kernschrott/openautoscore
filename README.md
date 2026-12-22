<p align="center">
  <img src="logos/openautoscore_logo.jpg" alt="OpenAutoScore Logo" width="300">
</p>

# openautoscore

Selbstgebautes Dart-Scoring: 3 Kameras erkennen die Darts (Python-Paket `openautoscore/`), das Scoreboard (`scoreboard/`: FastAPI-Backend, Vite/React-Frontend) zählt die Spiele. Die Fehlerquote lag zuletzt bei etwa 1 % (380 Darts, gemessen über die Korrekturen im Frontend).

## Funktionsweise

```
Kamera 1 ─┐                 Spitze + Dartachse                                  ┌─▶ WebSocket /api/v1/stream
Kamera 2 ─┼─▶ Differenzbild ─▶  je Kamera  ─▶ Achsenschnitt ─▶ Zustandsautomat ─┼─▶ HTTP /api/v1/board/reset, /api/v1/health
Kamera 3 ─┘                                   (sonst Mehrheit)                  └─▶ Journal + Debug-Bilder (optional)
```

Die Erkennung meldet nur, was am Board passiert. Spielregeln, Punkte und Statistik liegen im Scoreboard, das sich über `BOARD_WS_URL` verbindet.

## Voraussetzungen

- Dartboard mit 3 USB-Kameras rundherum
- Linux: Python 3 (mit `venv`), Node ≥ 20.19 bzw. ≥ 22.12 und npm
- oder Windows x64 mit dem fertigen Setup

## Schnellstart

**Linux:** `./start.sh [modus]` legt beim ersten Start die `.venv` und die Frontend-Abhängigkeiten an und startet Erkennung, Scoreboard-Backend (Port 8000) und Frontend (Port 5173).

- `live` (Standard): mit den Kameras
- `replay`: Simulator-Videos statt Kameras
- `mock`: ohne Erkennung, Würfe im Terminal tippen (`t20`, `d16`, `bull`, `takeout`, `help`). Optionen: `scoreboard/README.md`, Abschnitt „Ohne Board (Mock-Server)“. Der Mock schreibt in die echte `scoreboard/scoreboard.db`, zum Testen eine Kopie nehmen: `SCOREBOARD_DB_PATH=/tmp/mock.db ./start.sh mock`

Einzeln starten: `start_erkennung.sh` (nur Erkennung, `--port`/`--host` gehen an den Dienst) und `scoreboard/start.sh` (nur Scoreboard).

**Windows:** `openautoscore-setup.exe` installieren (ohne Administratorrechte) und das Programm öffnen. Das Setup ist unsigniert: SmartScreen warnt („Weitere Informationen“ → „Trotzdem ausführen“). Daten (Config, Referenzbilder, Datenbank, Log) liegen unter `%LOCALAPPDATA%\openautoscore` und bleiben bei der Deinstallation erhalten. Selbst bauen: [`packaging/README.md`](packaging/README.md).

## Kalibrierung

1. Andere Kamera-Programme beenden, sie belegen die Kameras.
2. Im Browser Startmenü → „Kalibrierung“.
3. Kameras je Position wählen (fester USB-Port, unter Linux `/dev/v4l/by-path/...`).
4. Board **leer**, normales Licht: „Referenzbild aufnehmen“. Die Bilder liegen in `frames/empty/` (nicht im Repo, auf jedem Rechner neu aufnehmen).
5. Fordert die Seite es an: in den markierten Bildern auf die aufgedruckte 20 tippen.
6. Overlay prüfen: Ringe und Zahlen liegen auf dem Board, ein Tipp auf die Triple-20 ergibt T20.
7. Spielen, Pfeile erst nach der Aufnahme ziehen, falsche Würfe im Frontend korrigieren.

Bei neuer Kameraposition oder anderem Licht das Referenzbild neu aufnehmen. Ohne Browser: `PYTHONPATH=. .venv/bin/python scripts/setup_cameras.py --capture --force` (Overlays in `calibration_check/`).

**Fehlersuche:**
- „Erkannte grüne Blöcke anzeigen“: erwartet sind 21 Blöcke (Bull + 20).
- „Overlay auf Live-Bild“: Passen die Ringe im Referenzbild, aber nicht live, hat sich Kamera oder Board bewegt.
- „UNSICHER“: zu wenige Ringkanten oder Restfehler zu groß (Mittel > 1 mm, Streuung > 2 mm). Normal ist eine Streuung um 0,8 mm.

## Schnittstelle

Standardport 3278 (in `config.toml`, entsteht beim ersten Start), alle Pfade unter `/api/v1/`: WebSocket `/api/v1/stream`, Reset `POST /api/v1/board/reset`, Lebenszeichen `GET /api/v1/health`. Vertrag, Beispiel-Ereignisfolgen und Abnahme-Checkliste: [`poc_backend.md`](poc_backend.md).

## Entwicklung

Erkennung verbessern:

1. Im Frontend Einstellungen → „Debug-Modus“ einschalten, spielen, falsche Würfe korrigieren.
2. Auswerten und an die Testbank anhängen:
   ```
   PYTHONPATH=. .venv/bin/python scripts/corrections.py --corrections frames/live/corrections.jsonl --journal frames/live/journal.jsonl --debug-dir frames/live/debug --export frames/live/cases.jsonl
   ```
3. Änderung offline prüfen:
   ```
   PYTHONPATH=. .venv/bin/python scripts/offline_eval.py --save vorher     # vor der Änderung
   PYTHONPATH=. .venv/bin/python scripts/offline_eval.py --compare vorher  # danach: welche Darts kippen
   PYTHONPATH=. .venv/bin/python scripts/replay_check.py                   # Simulator-Videos
   ```
4. Live bestätigen.

**Regel:** Eine Änderung gilt erst als Verbesserung, wenn sie auf Daten besser ist, an denen sie nicht gefunden wurde (mindestens zwei getrennte Datensätze), und sich live bestätigt.

## Lizenz

GNU Affero General Public License v3.0 (AGPL-3.0-only), Volltext in [`LICENSE`](LICENSE). Wer eine veränderte Fassung weitergibt oder sie anderen über ein Netzwerk zur Nutzung anbietet (z.B. als gehostetes Scoreboard), muss deren Quellcode unter derselben Lizenz zugänglich machen.
