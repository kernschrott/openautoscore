# OpenAutoScore Scoreboard

> Teil des Repos `openautoscore`. Erkennung und Scoreboard starten gemeinsam mit `../start.sh` (siehe Haupt-README). Dieses `start.sh` startet das Scoreboard allein gegen ein beliebiges Board.

Lokales Scoreboard für ein Board, ohne Cloud. Das Backend (FastAPI)
hängt am Board-WebSocket, zählt x01 und Cricket selbst und
pusht den Spielstand an ein React-Frontend (Vite). Dazu gibt es Spieler- und
Turnierverwaltung (SQLite) sowie zwei kleine Hilfstools:

| Datei | Zweck |
|---|---|
| `backend/` | FastAPI: Spiellogik (`game_logic.py`), Turniere, Persistenz |
| `frontend/` | React + Vite: Scoreboard, Setup, Spieler, Turniere, Einstellungen |
| `listener.py` | Schlankes Konsolen-Debug-Tool: gibt Board-Events als Log aus |
| `mock_server.py` | Simuliert das Board (WebSocket-Server), zum Testen ohne Hardware. Im Gesamt-Repo: `../start.sh mock [Optionen]` startet Mock, Backend und Frontend zusammen |
| `record.py` | Schneidet Events vom echten Dienst mit |
| `start.sh` | Startet Backend + Frontend mit einem Befehl |

## Schnellstart

```bash
./start.sh 192.0.2.10          # IP des Boards; Port 3278 ist Default
./start.sh 192.0.2.10 3278     # Port optional
```

`start.sh` setzt `BOARD_WS_URL`, richtet beim ersten Start `.venv` und
`node_modules` ein und startet das Backend (`127.0.0.1:8000`) und das Frontend
(Vite auf `0.0.0.0:5173`, erreichbar im Netzwerk; das Skript gibt die Adresse
aus). Ctrl+C beendet beide. Hängt ein Backend, hilft
`pkill -f "uvicorn backend.app"`.

- **Node:** Vite 8 braucht Node ≥ 20.19 bzw. ≥ 22.12. Das Skript prüft die
  Version und gibt einen Installationshinweis aus; bei Versionswechsel wird
  `node_modules` neu installiert.
- **Backend-Port:** `BACKEND_PORT=8001 ./start.sh <IP>`. Ist der Port belegt,
  nimmt das Skript den nächsten freien; Vite leitet `/api` und `/ws` über
  dieselbe Variable dorthin (`frontend/vite.config.ts`).
- Unter Ubuntu/Debian ggf. vorher `sudo apt install python3-venv python3-pip`.

### Ohne Board (Mock-Server)

`mock_server.py` ersetzt das Board: ein WebSocket-Server, zu dem sich das Backend
verbindet und der die gleichen Ereignisse sendet wie das echte Board. Gezählt
wird weiterhin im Backend, der Mock schickt nur Würfe.

Am einfachsten startet `../start.sh mock [Optionen]` (im Repo-Wurzelverzeichnis)
Mock, Backend und Frontend zusammen; die Befehle unten tippt man dann im selben
Terminal, Optionen wie `--game 501` gehen an den Mock. **Achtung:** Der Mock legt
Spieler und Matches in der echten `scoreboard.db` an. Zum Testen eine Kopie nehmen:

```bash
cp scoreboard/scoreboard.db /tmp/mock.db && SCOREBOARD_DB_PATH=/tmp/mock.db ./start.sh mock
```

Dieses `start.sh` ist nur für das echte Board. Einzeln startet man die drei Teile
am besten in drei Terminals und in dieser Reihenfolge, jeweils mit aktivierter
`.venv` des Repos (`source ../.venv/bin/activate`, dort ist `websockets` installiert):

```bash
python3 mock_server.py                                                                # 1: Mock (ws://localhost:3278/api/v1/stream)
BOARD_WS_URL=ws://localhost:3278/api/v1/stream uvicorn backend.app:app --port 8000   # 2: Backend
cd frontend && npm install && npm run dev                                             # 3: Frontend (http://localhost:5173)
```

Das Backend verbindet sich von selbst mit dem Mock (Log: „Verbunden“, der
Status-Punkt im Frontend wird grün). Das Backend bei Änderungen am Mock einfach
neu starten; der Mock merkt sich nichts.

**Per Hand spielen:** Im Mock-Terminal ein Match im Frontend starten und Würfe
eintippen:

| Eingabe | Wirkung |
|---|---|
| `s17`, `d16`, `t20`, `bull`, `dbull`, `miss` | Wurf (Single/Double/Triple/Bull/Bullseye/Fehlwurf) mit zufälliger Position im Feld |
| `move <dx> [dy]` | Letzten Dart um dx/dy mm verschieben (y nach oben) und mit `event: "Dart corrected"` und gleichem `numThrows` neu senden, wie der echte Dienst, wenn eine weitere Kamera die Position verbessert. Das Feld folgt der Position. Z.B. beim Ausbullen `bull`, dann `move 0 -3`: der Abstand zur Mitte muss sich sofort ändern |
| `takeout` / `to` | `Takeout in progress` senden |
| `reset` / `next` | Turn zurücksetzen (`numThrows=0`) |
| `motion <n>` | `motion_state` mit `darts=n` |
| `stats` | Ignoriertes `stats`-Event (Filter-Test) |
| `auto [n]` | Kompletten Turn simulieren (3 Würfe + Takeout + Reset), n-mal; die Darts landen mit Streuung (`skill`) |
| `game [score] [spieler] [legs]` | Komplettes x01-Spiel (Double Out) simulieren, siehe unten |
| `stop` | Laufende Spielsimulation abbrechen |
| `skill [pro\|club\|anfaenger]` | Streuung der Bot-Würfe setzen bzw. anzeigen |
| `quit` | Beenden |

**Ganzes Spiel simulieren (`game`):** `game 501 3 2` (oder beim Start
`python3 mock_server.py --game 501 --players 3 --legs 2`) spielt ein x01 mit
Double Out, Straight In, 3 Spielern und 2 Legs zum Sieg. Der Mock legt dazu
Spieler („Mock 1“ …, vorhandene gleichen Namens werden wiederverwendet) und
Match über die REST-API des Backends an, startet es und bullt bei 2-3 Spielern
zuerst aus wie das Backend (ein Dart je Spieler aufs Bull, bei Gleichstand unter
3 mm werfen die Betroffenen neu; der Gewinner beginnt). Bei 4 Spielern bullt das
Backend nicht aus. `--no-bull-out` schaltet das Ausbullen ab. Danach spielt er Aufnahme für
Aufnahme bis zum Matchende: Die Bots werfen auf T20, nehmen Finish-Routen
(`T20 T20 Bull` …) und setzen auf ein gutes Double, Busts und Leg-Wechsel
inklusive. Dabei sieht man im Frontend Scoreboard, Checkout-Vorschläge, Erfolge
und Siegerscreen; danach zeigt „Statistik“ alle drei Tabs mit echten Daten.
Der Mock wartet, bis sich das Backend verbunden hat.

**Heatmap testen:** Jeder Bot-Dart hat `coords`, normalverteilt um das Zielfeld
gestreut; das getroffene Feld ergibt sich aus der Position (ein Wurf auf T20 kann
S20, S1, T5 oder daneben landen). Damit gruppieren sich die Treffer in der
Heatmap um die Triple 20 und die Doubles. Die Streuung ist wählbar:

| `skill` | Streuung (σ) | Wirkung |
|---|---|---|
| `pro` | ca. 8 mm | enge Gruppe um T20, schnelle Legs |
| `club` (Standard) | ca. 15 mm | typischer Vereinsspieler, Ø etwa 40-50 |
| `anfaenger` | ca. 24 mm | breite Streuung, viele Busts, lange Legs |

Optionen für `mock_server.py`:

| Option | Bedeutung |
|---|---|
| `--game SCORE` | x01-Spiel starten, sobald das Backend verbunden ist (z.B. `301`, `501`) |
| `--players N` / `--names A,B,C` | Spielerzahl 1-4 (1 = Training) bzw. Namen; Standard 2 Spieler |
| `--legs L` | Legs zum Sieg (Standard 1) |
| `--skill pro\|club\|anfaenger` | Streuung der Bot-Würfe (Standard `club`) |
| `--delay S` | Sekunden zwischen zwei Darts (Standard 0,8; `0.05` für einen schnellen Durchlauf) |
| `--api URL` | Backend für das Match-Setup (Standard `http://127.0.0.1:8000`) |
| `--no-setup` | Kein Match anlegen: du hast es in der UI gestartet (gleiche Spielerzahl, Startscore und Einstellung zum Ausbullen), der Mock spielt nur die Würfe |
| `--no-bull-out` | Ohne Ausbullen spielen (Standard: Ausbullen bei 2-3 Spielern) |
| `--demo` | Endlos zufällige Aufnahmen ohne Spielstand und ohne Tastatur |
| `--host` / `--port` | Default `ws://0.0.0.0:3278/api/v1/stream` |

Beispiele:

```bash
python3 mock_server.py --game 301 --players 2 --skill pro            # schnelles Duell, enge Gruppe
python3 mock_server.py --game 501 --players 4 --legs 3 --delay 0.2   # Vierer-Runde, flott
python3 mock_server.py --game 501 --names Anna,Ben,Cem --skill anfaenger
```

Hinweise: Das Backend muss laufen und mit dem Mock verbunden sein, sonst bricht
die Simulation nach 30 s mit einem Hinweis ab. Läuft schon ein Match, meldet der
Mock den Konflikt (erst abbrechen oder `--no-setup`). Der Mock beantwortet auf
demselben Port wie der WebSocket auch `POST /api/v1/board/reset` (↻-Button im Frontend,
sendet `Throw`/0 mit `event: "Manual reset"`; während einer Spielsimulation
abgelehnt) und `GET /api/v1/health`. Kalibrierung und Debug-Modus kennt er nicht
(404), das Frontend zeigt dann einfach keinen Kalibrier-Hinweis.

### Konfiguration

`BOARD_WS_URL` (gilt für Backend und `listener.py`), Default
`ws://localhost:3278/api/v1/stream` (= Mock-Server):

```bash
BOARD_WS_URL=ws://192.0.2.10:3278/api/v1/stream python3 listener.py
```

Backend/Frontend einzeln starten:

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r backend/requirements.txt
BOARD_WS_URL=ws://localhost:3278/api/v1/stream uvicorn backend.app:app --reload --port 8000
cd frontend && npm install && npm run dev
```

REST-Snapshot: `GET /api/live/current`, Live-Updates: `ws://localhost:8000/ws/live`,
Match-Statistik: `GET /api/matches/{id}/stats`.
Für `listener.py`: `pip3 install websockets`.

### Tests

```bash
pip install -r backend/requirements-dev.txt   # einmalig
pytest                                        # im Projekt-Root
```

Brauchen weder Board noch Mock-Server; Turnier-Tests laufen gegen SQLite im
Speicher. Frontend-Typecheck/Build: `cd frontend && npm run build`.

## Board-Protokoll

Der Socket liefert `state`-Events (Würfe, Takeout, Dienststatus). `motion_state`,
`cam_stats` und `stats` kamen im Mitschnitt am echten Dienst nie und werden
ignoriert.

### `state`: `status`-Werte

| status | Bedeutung |
|---|---|
| `Throw` + `numThrows > 0` | Wurf 1 oder 2 erkannt |
| `Takeout` + `numThrows == 3` | 3. Wurf erkannt (anderer Status als die ersten zwei!) |
| `Takeout in progress` | Spieler entfernt die Pfeile. Nach 1-2 Darts (z.B. frühem Bust/Checkout) kommt er **direkt**, ohne vorheriges `Takeout` |
| `Throw` + `numThrows == 0` | Turn-Reset nach Takeout |
| `Stopping` → `Stopped` | Board-Dienst wird beendet (`running: false`) |
| `Starting` → `Throw` (`event: "Started"`) | Dienst startet wieder (`running: true`) |

Jedes Event enthält außerdem `running`, `connected` und `event` (Auslöser:
`Stopping`, `Stopped`, `Starting`, `Started`, `Throw detected`,
`Takeout started`, `Takeout finished`, `Manual reset`).

Beobachtungen (`record.py`):
- `connected` war immer `true`; das Backend wertet es nicht aus.
- Beim Verbinden kommt **kein** aktueller Zustand, der erste Stand erst mit dem
  nächsten Event.
- Wird der Dienst hart beendet, bricht der Socket ohne Close-Frame ab.

### Wurf-Objekt (`throws[]`)

```json
{"bouncer": false,
 "coords": {"x": 0.029, "y": -0.217},
 "segment": {"bed": "SingleInner", "multiplier": 1, "name": "S3", "number": 3}}
```

- `coords`: Mitte = 0/0, **y zeigt nach oben** (S3 liegt unten, y < 0). Normiert
  auf den Scheibenradius; dass 1,0 genau dem Außenrand des Doubles entspricht,
  ist plausibel, aber nicht am Rand verifiziert.
- `segment.bed`: u.a. `SingleInner`, `Outside` (Fehlwurf, `name` wie `M20`,
  `multiplier: 0`). Die `bed`-Namen für Triple/Double/Bull sind nicht
  mitgeschnitten; das Frontend verlässt sich nicht darauf.
- **Bulls:** Das Board meldet sie womöglich als `S25`/`D25`, `25`/`50` oder
  `Bull`. `normalize_segment` (`backend/game_logic.py`) bildet alles auf `SB`
  bzw. `DB` ab. Die echte Schreibweise ist unbestätigt (am Board einen Bull
  werfen und die `WURF`-Zeile von `listener.py` prüfen).

### `listener.py`

Gibt Trigger auf der Konsole aus: `WURF 1 / 2` (`Throw`), `WURF 3 + Alle 3
geworfen` (`Takeout`, `numThrows == 3`), `Take-out Mode AKTIV` (`Takeout in
progress`), `Pfeile entfernt` (`Throw`, `numThrows == 0` nach Takeout).

## Spiellogik

Zentral in `backend/game_logic.py` (`MatchRunner`). Die folgenden Regeln sind
kein x01-Spezifikum, sondern ein Vertrag, den **jeder künftige Spielmodus**
einhalten muss; bei neuen Modi diese Mechanik wiederverwenden, nicht umgehen.

- **Live-Score:** Der Score wird nach *jedem* Dart neu berechnet (committeter
  Score minus bisherige Darts des laufenden Visits), nicht erst nach der
  Aufnahme.
- **Feste Wurf-Slots:** Alle Slots einer Aufnahme (x01: 3) werden immer
  angezeigt; nicht erkannte erscheinen als Platzhalter.
- **Korrektur-Fenster:** Jeder Slot der laufenden Aufnahme kann jederzeit
  gesetzt oder überschrieben werden, auch wenn die Kamera nichts gemeldet hat
  (Falscherkennung und nicht erkannter Wurf laufen über denselben Mechanismus).
  Das Fenster bleibt über `Throw` → `Takeout` → `Takeout in progress` offen und
  schließt erst beim Commit.
- **Commit beim Reset, nicht beim Takeout:** Verrechnet wird erst beim
  Reset-Event (`Throw`, `numThrows == 0`); bis dahin ist der Score eine
  Live-Vorschau, bei Bust wird auf den vorherigen Wert zurückgesetzt. Scharf
  geschaltet wird der Commit durch `Takeout` **oder** `Takeout in progress`
  (mindestens ein Dart erkannt oder eingetragen), weil das Board nach 1-2 Darts
  `Takeout` überspringt. Ein Takeout ganz ohne Dart schaltet nicht weiter
  (Schutz vor Fehlauslösung, z.B. Hand vor der Kamera).
- **Darts nach dem Leg-Gewinn zählen nicht:** Nach einem gültigen Checkout
  werden weitere Darts der Aufnahme ignoriert (`ignored` in `current_throws`):
  sichtbar, aber durchgestrichen, ohne Wirkung auf Score und Statistik. Wird
  der Checkout-Dart korrigiert, zählen sie wieder.
- **Nach Matchende keine Zählung:** Bei `match_completed` setzt `MatchRunner`
  `match_finished` und ignoriert Board-Events bis zum nächsten `load_match()`
  bzw. `configure()`. Der Siegerscreen bleibt stehen, bis Rematch oder Beenden.
  Dasselbe gilt im Leerlauf (Start, nach Abbruch: `to_idle`). Dort meldet das
  Backend nur `dart_detected` für den Wert-Toast, gezählt wird nichts.
- **Manueller Commit als Fallback:** `POST /api/live/commit-takeout` (Button
  „Takeout bestätigen & weiter“) committet den Visit sofort, unabhängig vom
  Board. Nötig, weil das Board bei einem komplett nicht erkannten Pfeil
  u.U. nie von selbst in den Reset wechselt.

### x01

Start-Score ist dem Protokoll nicht bekannt und wird lokal verwaltet (Default
501). Check-in und Check-out sind getrennt wählbar: `straight` (jedes Feld),
`double`, `master` (Double oder Triple); Standard Straight In / Double Out
(`matches.x01_in`/`x01_out`, im Snapshot `x01_in`/`x01_out`; `opened` pro Seite
zeigt, ob sie im Leg schon „drin“ ist).

- Darts vor dem Check-in zählen 0 (bleiben aber Darts der Aufnahme). Das In gilt
  auch nach einem Bust weiter und muss in jedem neuen Leg neu erfüllt werden.
- Restwert 1 ist nur bei Straight Out spielbar (sonst Bust); ein Finish mit dem
  falschen Feld ist ein Bust. Regeln in `_evaluate_x01_visit` (`dart_satisfies`).
- Turniere haben dieselben Optionen (`tournaments.x01_in`/`x01_out`, Auswahl
  über `X01RuleSelect`); alle Matches erben sie.
- Neue DB-Spalten werden in bestehenden SQLite-Dateien beim Start automatisch
  ergänzt (`backend/db.py`, `_add_missing_columns`).

### Seiten, Teams, Training

Es gibt keine festen „Spieler 1/2“, sondern 1-4 **Seiten** (`sides`): ein
einzelner Spieler (Free-for-all, 1-4 Seiten) oder ein festes 2er-Team (genau 2
Seiten à 2 Spieler). Eine einzelne Seite ist der **Training-Modus** (x01 und
Cricket): der Spieler ist bei jeder Aufnahme wieder dran; bei Cricket gewinnt,
wer alle 7 Zahlen schließt (Überwürfe geben ohne Gegner keine Punkte).

- **Wurfreihenfolge:** Ein fester Rotationsplan aus (Seite, Slot)-Paaren wird
  beim Matchstart gebaut: bei Teams strikt abwechselnd (A1, B1, A2, B2, …), bei
  Free-for-all reihum. Welche Seite ein Leg eröffnet, rotiert pro Leg
  (`leg_start_pos`).
- **Ausbullen** (`matches.bull_out`, im Setup Standard „ein“, nicht im
  Training): Vor dem ersten Leg wirft je Seite ein Spieler einen Dart aufs
  Bull, im Team ein zufällig gewählter. Per Kamera nur bei 2-3 Seiten
  (`MAX_BULL_OUT_SIDES`): alle Darts müssen in eine Board-Aufnahme passen, die
  Erkennung beginnt erst nach dem Takeout neu. Bei 4 Spielern bullen alle von
  Hand aus und tippen die Plätze im Setup nacheinander an (Schritt „Ausbullen —
  Reihenfolge“); das Match wird dann in dieser Reihenfolge ohne `bull_out`
  angelegt. Die Darts der Aufnahme gehören der Reihe nach den Werfern; Korrektur, Takeout und manueller Commit
  wie bei einer normalen Aufnahme, gezählt wird nichts. Ergebnis ist die
  **komplette** Wurfreihenfolge (x01 und Cricket): verschiedene Ringe
  entscheiden immer (DB vor SB vor anderem Feld vor Miss), im selben Ring der
  Abstand aus `coords`. Weniger als 3 mm Unterschied (`BULL_OUT_TIE_MM`) oder
  ein Dart ohne `coords` im selben Ring ist ein Gleichstand: nur diese Seiten
  werfen neu. Im Team beginnt für jede Seite der Spieler, der ausgebullt hat.
  Umgeordnet werden nur `side_order`/`slot_orders`, nie die Seiten-Indizes (DB).
  Snapshot: `bull_out` (laufend, sonst `null`) und `side_order`; Events
  `bull_out_round` und `bull_out_completed`. Karten und Cricket-Spalten stehen
  von links nach rechts in Wurfreihenfolge (`side_order`). Ab Leg 2 rotiert der Eröffner wie
  gewohnt, ausgehend von dieser Reihenfolge. **Rematch** bullt nicht aus: der
  letzte Sieger beginnt, die anderen folgen in der bisherigen Reihenfolge.
- **Team-Score ist gemeinsam:** Ein Team teilt sich einen x01-Score bzw. ein
  Cricket-Board. Einzelstatistiken (3-Dart-Average, MPR, 180er) laufen pro
  Spieler (Seat = Seiten-Index + Slot-Index, nicht Spieler-ID).

### Cricket

Ziele sind 20-15 und Bull. Drei Marks (Single 1, Double 2, Triple 3) schließen
eine Zahl; weitere Treffer zählen als Punkte, solange mindestens eine gegnerische
Seite sie noch nicht geschlossen hat. Bull: Single = 1 Mark (25), Bullseye = 2
Marks (50). Sieger: alle 7 geschlossen **und** Punktestand ≥ allen Gegnern.
Optional **Cut-Throat** (`cricket_cutthroat`): Treffer auf eine selbst
geschlossene Zahl gehen als Punkte an jede Seite, die sie noch offen hat; die
wenigsten Punkte gewinnen (alle 7 zu **und** Punktestand ≤ allen Gegnern). Der
provisorische Sieg-Peek feuert, sobald ein schließender Wurf erkannt wird,
committet wird aber erst beim Reset.

### Turniere

`backend/tournament_logic.py`: zwei x01-Formate für Einzelspieler (kein
Team-Modus), wählbar über `POST /api/tournaments`. Jedes gespielte Turnier-Match
ist ein normales `Match` (`Match.tournament_match_id`); das Modul verwaltet nur
die Bracket-/Tabellen-Buchhaltung darüber.

- **Turnierbaum (KO):** Zufallsauslosung, Standard-Seeding (`_seeding_order`,
  Seed 1 und 2 treffen erst im Finale aufeinander). Nicht-Zweierpotenzen
  bekommen Freilose.
- **Liga mit Endspielen:** Jeder gegen jeden (`_round_robin_pairs`), Tabelle
  nach Siegen, dann Legs-Differenz. Nach der Liga zieht die Top-
  `playoff_size` (Standard 4) in ein KO-Playoff ein, geseedet nach Tabellenplatz.

Ein Sieg wird über `persistence.persist_match_completion` erkannt und
kaskadiert automatisch (Gewinner rückt nach bzw. löst den Playoff-Übergang aus).

## Frontend

- **Scoreboard:** Wurf-Badges (Antippen korrigiert; grün = korrigiert,
  durchgestrichen = ignoriert, `+` = leer) und eine virtuelle Dartscheibe
  (`DartBoard.tsx`) mit den Darts an den Board-`coords`. Tippen auf die Scheibe
  trägt den ersten leeren Slot ein bzw. korrigiert den angetippten Dart
  (`segmentAt` in `utils/dartboard.ts`, optionales `coords` an
  `POST /api/live/correct-throw`); der Dart-Picker bleibt als Alternative.
  Manuell gesetzte Darts erscheinen als gestrichelter Ring in der Segmentmitte.
  Marker lassen sich auch **ziehen** (Maus/Touch): beim Ziehen steht das
  Zielfeld über dem Marker, Loslassen korrigiert den Dart mit diesem Punkt.
  Kurzes Antippen wählt ihn wie bisher aus. Nach der Aufnahme (3 Darts oder
  Takeout) **zoomt** die Scheibe weich auf den Bereich der Treffer
  (`zoomToDarts`); die Marker behalten dabei ihre Größe. Der Knopf unter der
  Scheibe schaltet zwischen „Zoom auf Treffer“ und „Ganze Scheibe“, mit der
  nächsten Aufnahme gilt wieder der Automatismus.
  Bei x01 steht die Summe der Aufnahme groß als viertes Feld neben den drei
  Darts (bei Bust rot mit „Bust“ und 0). Alles, was sich während der Aufnahme
  ändert (Summe, Zoom-Knopf, Checkout-Badges), hat festen Platz, damit beim
  ersten Dart nichts nach unten rutscht.
- **Duell-Layout:** Bei x01 mit genau zwei Seiten steht die Scheibe mittig,
  links und rechts je eine Karte (aktive Seite mit Seiten-Verlauf, Leg-Ø und
  Match-Ø, gewonnene Legs im Kästchen) und oben die Wurfleiste der Aufnahme.
  Cricket, Training und 3-4 Seiten behalten das gestapelte Layout; auf
  schmalen Viewports rutscht die Scheibe unter die Karten.
- **Takeout:** Solange `takeout_active`, hat die Scheibe einen gelben Rahmen und
  ein kurzer „TAKEOUT“-Stempel erscheint auf ihr.
- **Siegerscreen:** Ganzer Bildschirm abgedunkelt, darauf eine ruhige Karte mit
  Lorbeerkranz, Gewinnername, kurzem Konfetti-Stoß und den Endknöpfen (Rematch,
  Statistik, Beenden). Der Checkout-Erfolg erscheint als goldene Zeile. Solange
  der Sieg noch nicht gewertet ist, blendet „Letzten Wurf korrigieren“ den
  Screen aus: Scheibe und Darts sind dann bedienbar, „Fertig“ holt ihn zurück.
  Ändert die Korrektur den Ausgang, verschwindet er von selbst. Danach bleibt
  die Scheibe mit den Darts der letzten Aufnahme stehen (`lastThrows` aus
  `useLiveMatch`).
- **Spielstatistik:** Nach Matchende öffnet „Statistik“ (nicht bei Abbruch) drei
  Tabs, geladen über `GET /api/matches/{id}/stats` (`backend/match_stats.py`;
  die Match-ID merkt sich `useLiveMatch` aus `match_completed`).
  *Statistiken*: Ø 3 Darts, Ø First 9, 180er/140+/100+, höchstes Finish,
  bestes Leg, Busts (Cricket: MPR, Marks, Punkte), bei Teams pro Spieler.
  *Heatmaps*: Treffer auf der Dartscheibe je Spieler und optional je Leg
  (`DartBoard` mit `overlay`); Darts ohne `coords` (manuell gesetzt) fehlen in
  der Karte, zählen aber in der Trefferliste. *Aufschlüsselung*: pro Leg ein
  Verlaufsgraph (x01: Restscore, Cricket: Punkte; handgebautes SVG in
  `ScoreChart.tsx`) und die Aufnahmentabelle. Die Linienfarben sind die Tokens
  `--series-1..4` in `index.css`.
- **Cricket-Tabelle:** Von allen Seiten geschlossene Zahlen („tot“) sind rot.
- **Werkzeugleiste (oben rechts):** `☰ n` Log (Overlay, schließt per Klick
  daneben, ✕ oder Esc), `↶` letzte Aufnahme zurücknehmen, `↻` Board-Reset,
  `✕` Spiel abbrechen (mit Rückfrage).
  `↶` (#43, `POST /api/live/undo-visit`): holt die Aufnahme des vorherigen
  Spielers zurück, seine Darts sind wieder korrigierbar, „Korrektur bestätigen“
  wertet sie neu. Nur ein Schritt, nur im laufenden Leg (ein beendetes Leg ist
  schon gespeichert) und erst, wenn die laufende Aufnahme leer ist. Während der
  Korrektur zählt das Board nicht; was es meldet, wird nach dem Bestätigen
  übernommen (`MatchRunner.undo_last_visit`).
  Der Reset löst am Board `POST http://<IP>:3278/api/v1/board/reset` aus; das Backend
  leitet ihn weiter (`POST /api/live/reset-board`, Adresse aus
  `BOARD_WS_URL`), weil der Browser das Board wegen CORS nicht direkt
  erreicht.
- **Oben links:** Dark/Light-Umschalter (nur im Standard-Theme; System-Theme als
  Vorauswahl, im Browser gespeichert, `hooks/useTheme.ts`) und Status-Punkt
  (`StatusIndicator`, fragt alle 5 s `GET /api/live/current`; Tooltip nennt den
  Zustand). Grün: Backend läuft und Board verbunden. Gelb: Verbindungsaufbau,
  keine Verbindung zum Board oder Dienst startet/stoppt. Rot: Backend nicht
  erreichbar oder Board-Dienst beendet. Der Dienst-Zustand
  (`board_state`: `stopping`/`stopped`/`starting`/`running`, `null` =
  unbekannt) kommt aus den `state`-Events.
- **Wert-Toast (Detection-Check):** Solange kein Match zählt, sendet das Backend
  pro erkanntem Dart `dart_detected` (`MatchRunner._detect_dart`). Auf Startmenü,
  Setup, Spieler, Turnieren und Einstellungen erscheint ca. 1 s ein Stempel im
  Bust-Stil mit dem Feld (`T20`, `BULL`, `BULLS-EYE`, `MISS`). Im Spiel nicht.
  Korrigiert der Board-Dienst den letzten Dart (weitere Kamera, gleiche
  Dartzahl, anderes Segment), kommt `dart_detected` erneut mit neuer `id` und
  dem endgültigen Feld.
- **Skalierung:** Die Basisschrift ist fluid (`clamp(18px, min(1.45vw, 2.6vh),
  44px)` in `index.css`; Full HD ≈ 28px). Alles steht in `rem`, die Oberfläche
  wächst so mit dem Viewport. Neue Größen bitte ebenfalls in `rem`/`vh`, nicht
  in px.
- **Einstellungen:** Design wählen (siehe Themes) und Erfolge global
  ein-/ausschalten (`hooks/useSettings.ts`), beides je Gerät im Browser
  gespeichert.

### Themes

Vier Designs, je Gerät in den Einstellungen wählbar: Standard dunkel/hell,
**Retro** (LED-Anzeigetafel: Tabelle mit einer Zeile je Spieler, Rest, Legs und
Summe als 7-Segment-Ziffern, Amber auf Schwarz, bei Bust „bUSt“) und
**Cyberpunk** (HUD-Kopf, Panels mit abgeschrägten Ecken und Neon je Spieler,
Scanlines, Glitch bei Bust). Retro und Cyberpunk haben ein eigenes Layout für
x01; Cricket und das Ausbullen zeigen sie im Standard-Layout mit ihren Farben.
Alle anderen Seiten (Menü, Spieler, Statistik ...) nehmen nur die Farben und
Schriften des Themes.

Aufbau (drei Schichten):

- **Logik:** `hooks/useScoreboardModel.ts` enthält alles, was das Live-Scoreboard
  weiß und tut (Korrektur, Auswahl, Zoom, Commit, Checkout-Weg, Summe,
  Reihenfolge). Neue Spiellogik gehört hierher, dann haben sie alle Layouts.
- **Bausteine:** `components/scoreboard/parts.tsx` (Wurfleiste, interaktive
  Scheibe, Hinweis, Takeout/Commit/Picker, Ausbullen). Ein Theme gestaltet sie
  über `skin`, ein eigenes CSS-Modul mit denselben Klassennamen wie
  `Scoreboard.module.css`; die Regeln stehen unter der Wurzelklasse des Layouts
  (`.root .dart`).
- **Aussehen:** Tokens in `index.css` (dark/light) bzw.
  `themes/<id>/tokens.css` unter `:root[data-theme='<id>']`, Layouts in
  `themes/<id>/`, Register in `themes/index.ts` (fehlt einem Theme ein Layout,
  gilt das Standard-Layout). Theme-spezifische Tokens: `--font-body`,
  `--font-display`, `--font-digits`, `--glow`, `--seg-glow`/`--seg-off`
  (`SevenSegment`), `--on-strong` (Text auf CTA-/Akzentflächen), `--board-*`
  (Farben der Dartscheibe).

Neues Theme: Id in `THEME_IDS` (`hooks/useTheme.ts`) und im Inline-Script von
`index.html`, `themes/<id>/tokens.css` anlegen und in `themes/index.ts`
importieren, Eintrag in `THEMES`, optional ein eigenes Layout. Schriften nur
lokal einbinden (`public/fonts/`), kein CDN: der Dart-PC läuft offline.

### Erfolge (x01)

`utils/achievements.ts` erkennt im Frontend Erfolge der laufenden Aufnahme,
live sobald der Wurf steckt (Checkouts sofort, Punkte-Erfolge mit dem 3. Dart).
Eine Korrektur nimmt das Banner zurück oder ersetzt es. Pro Aufnahme erscheint
nur der höchstpriorisierte Erfolg (Checkouts vor Punkten).

| Kategorie | Erfolge |
|---|---|
| Punkte | Low Ton (100-139), High Ton (140-179), Ton 80 (180), Hat Trick (3× Bull), Three in a Bed (3× gleiches Segment), White Horse (3 verschiedene Triples) |
| Checkout | 9-Darter (nur 501), The Big Fish (170), Shanghai (S+T+D derselben Zahl), High Finish (100-169), Mad House (D1), Bullseye Finish, Short Leg (<15 Darts, ab 501) |
| Spaß | Fish & Chips (26), Heinz (57), Devil (66), No Score (3 Fehlwürfe) |

Nicht umgesetzt: „Robin Hood“ (das Board liefert nur Segmente) und „Bust“
(hat den eigenen Stempel).

### Checkout-Vorschläge (x01)

`utils/checkout.ts` zeigt unter dem Restwert jeder Seite einen Finish, sobald er
in den noch verfügbaren Darts der Aufnahme möglich ist (für die aktive Seite
adaptiv zur Zahl der geworfenen Darts). Quelle ist eine Checkout-Tabelle
(`CHECKOUT_TABLE`); braucht sie mehr Darts als übrig, greift eine Kosten-Suche
(bevorzugt D20/D16/D8/D10 als Abschluss, kürzeste Route zuerst). Bei Straight/
Master Out entfällt die Tabelle, die Suche nimmt jedes bzw. ein Double/Triple
als letzten Dart. Bogey-Zahlen (169, 168, 166, 165, 163, 162, 159) zeigen
bewusst keinen Vorschlag.

## Board-Befehle

Lebenszeichen und Reset des Boards (der Reset hängt auch am `↻`-Button):

```bash
curl http://192.0.2.10:3278/api/v1/health
curl -X POST http://192.0.2.10:3278/api/v1/board/reset
```

Für erweiterte Logs in `listener.py` `level=logging.INFO` auf `logging.DEBUG`
setzen.
