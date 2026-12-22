# Schnittstellenvertrag: Erkennung ↔ Scoreboard

> **Status:** Ursprünglich als Kontext-Dokument für das Erkennungsprojekt geschrieben (daher der PoC-Ton).
> Erkennung und Scoreboard liegen inzwischen im selben Repo (`openautoscore/` und `scoreboard/`), die
> Erkennung läuft live. Dieses Dokument gilt weiter als **Quelle der Wahrheit für Events und Status**;
> Abschnitte 8 und 9 (PoC-Stufen, Übergabe an ein neues Projekt) sind historisch.

Es beschreibt, was der Erkennungsdienst (3 Kameras → Dart-Erkennung) über WebSocket/HTTP liefern muss,
damit das Scoreboard (`scoreboard/`) ihn nutzen kann. Das Scoreboard wählt die Quelle nur über die
Umgebungsvariable `BOARD_WS_URL`.

Alles unter „Vertrag" ist aus dem Code von `scoreboard` abgeleitet
(`backend/board_client.py`, `backend/game_logic.py`) bzw. aus Mitschnitten des
echten Dienstes (`record.py`, README „Board-Protokoll"). Was nur vermutet
oder nie beobachtet wurde, steht in Abschnitt 6.

## 1. Ziel und Begriffe

**Ziel:** Die Kameras am Dartboard selbst auswerten und das
Ergebnis so veröffentlichen, dass das Scoreboard es direkt nutzen kann.

**Was bleibt in `scoreboard`, was liefert das neue Projekt?**

| Bleibt in scoreboard | Liefert das neue Projekt |
|---|---|
| Spielmodus, Startscore, Spieler, Regeln (x01/Cricket, Double Out …) | Erkennung: *welcher Dart steckt wo* |
| Punktezählung, Bust, Checkout, Statistik, Datenbank | Zustand der Aufnahme (Wurf, Takeout, Pfeile entfernt) |
| Korrektur falsch erkannter Darts im Frontend | Dienst-Zustand (läuft/stoppt/startet) |

## 2. Architektur

```
 Kamera 1 ─┐
 Kamera 2 ─┼─▶ Erkennung ─▶ Fusion ─▶ Zustandsautomat ─┬─▶ WebSocket  ws://<host>:3278/api/v1/stream   (Events, Push)
 Kamera 3 ─┘   pro Kamera   (Koordinate    (Throw/Takeout/ │
                             → Segment)      Reset)        └─▶ HTTP       http://<host>:3278/api/...   (Kommandos)
                                                                   │
                       scoreboard:  backend/board_client.py ◀─────┘
                                              │  handle_event()
                                              ▼
                                        MatchRunner ─▶ /ws/live ─▶ React-Frontend
```

**Warum WebSocket *und* HTTP?** Die Würfe passieren unvorhersehbar. Das
Scoreboard soll sofort reagieren, ohne nachzufragen (Polling). Dafür ist ein
WebSocket richtig: der Server *pusht* jedes Ereignis. Einzelne Kommandos
(„Board zurücksetzen") sind klassische Anfrage/Antwort und gehören auf HTTP.

## 3. Vertrag (muss erfüllt sein)

### 3.1 Transport

- WebSocket-**Server** unter `ws://<host>:3278/api/v1/stream` (Port und Pfad sind
  Default von `BOARD_WS_URL`; andere Werte gehen, wenn die Variable passt).
- Richtung nur Server → Client. `scoreboard` sendet nichts zurück.
- Jede Nachricht ist ein **JSON-Text-Frame**. Ungültiges JSON wird protokolliert
  und übersprungen, bricht aber nichts.
- **Mehrere Clients** gleichzeitig müssen möglich sein (z.B. Backend + `record.py`
  + `listener.py`).
- Der Client verbindet sich selbst neu (mit Backoff, `websockets.connect` als Endlosschleife). Der Server darf also
  ohne Close-Frame wegbrechen (der echte Dienst tut das beim harten Beenden).
- Beim Verbinden ist **kein** Anfangszustand nötig (der echte Dienst sendet
  keinen; der erste Stand kommt mit dem nächsten Event). Ein freiwilliger
  Anfangs-Reset `Throw`/`numThrows: 0` ist unschädlich.

### 3.2 Envelope

```json
{"type": "state", "data": { ... }}
```

- Nur `type: "state"` wird ausgewertet.
- Andere Typen dürfen zusätzlich gesendet werden und werden ignoriert:
  `motion_state`, `cam_stats`, `stats` (und alles Unbekannte).

### 3.3 `state.data`

| Feld | Typ | Pflicht | Bedeutung / Auswertung |
|---|---|---|---|
| `status` | string | **ja** | Zustand, siehe 3.4 |
| `numThrows` | int | **ja** | Anzahl der Darts der laufenden Aufnahme (0-3) |
| `throws` | array | **ja** | Alle Darts der Aufnahme bisher, siehe 3.5 |
| `running` | bool | empfohlen | `false` = Dienst beendet. Fehlt es, gilt `true` |
| `connected` | bool | optional | wird vom Backend **nicht** ausgewertet (immer `true` im Mitschnitt) |
| `event` | string | optional | wird **nicht** ausgewertet (Auslöser, z.B. `Throw detected`, `Takeout started`, `Takeout finished`, `Manual reset`, `Started`) |

### 3.4 `status`: Zustandsautomat

Der Ablauf einer Aufnahme ist der Kern des Vertrags. Das Backend **committet**
eine Aufnahme (Punkte verrechnen, nächster Spieler) erst beim Reset.

| Reihenfolge | `status` | `numThrows` | `throws` | Wirkung im Backend |
|---|---|---|---|---|
| 1. und 2. Dart | `Throw` | 1, 2 | 1, 2 Einträge | Live-Vorschau des Spielstands |
| 3. Dart | **`Takeout`** | 3 | 3 Einträge | Aufnahme „scharf": Commit wird beim Reset ausgelöst. **Nicht** `Throw`! |
| Spieler zieht die Pfeile | `Takeout in progress` | 1-3 | wie zuvor | Takeout-Anzeige (gelber Rahmen). Wurde schon ein Dart gemeldet, ist die Aufnahme jetzt ebenfalls scharf |
| Brett leer | **`Throw`** | **0** | `[]` | **Reset = Commit.** Score verrechnet, nächster Spieler |
| Dienst fährt herunter | `Stopping` → `Stopped` | egal | egal | Status-Punkt rot; zählt nicht mehr (`running: false`) |
| Dienst startet | `Starting` → `Throw` (`running: true`) | 0 | `[]` | Status-Punkt gelb, dann grün |

Wichtige Regeln:

- **Nach 1-2 Darts** (z.B. Bust oder Checkout) gibt es **kein** `Takeout`. Der
  Dienst springt direkt auf `Takeout in progress`, sobald die Pfeile entfernt
  werden. Das Backend verlässt sich darauf.
- **Reset nur, wenn die Pfeile wirklich entfernt sind.** Ein zu früher Reset
  committet die Aufnahme, bevor der Spieler fertig ist. Ein Takeout **ganz ohne
  Dart** (Hand vor der Kamera) schaltet das Backend nicht weiter, ist also
  verschmerzbar, aber trotzdem unerwünscht.
- Bleibt der Reset ganz aus (z.B. ein nicht erkannter Pfeil), kann das Backend
  per Button manuell committen. Der Dienst darf dann trotzdem später Reset senden.
- `Throw` mit `numThrows > 0` und `Takeout` tragen **die komplette Liste**, nicht nur den neuen Dart.

### 3.5 Wurf-Objekt (`throws[]`)

```json
{
  "bouncer": false,
  "coords": {"x": 0.029, "y": -0.217},
  "segment": {"bed": "SingleInner", "multiplier": 1, "name": "S3", "number": 3}
}
```

- **Liste ist kumulativ und geordnet.** `numThrows == len(throws)`,
  `throws[-1]` ist der neueste Dart. Das Backend übernimmt in jedem Event die
  **ganze** Liste. Der Dienst darf also einen früheren Dart nachträglich
  korrigieren (z.B. nach besserer Kamerasicht), indem er ihn in der nächsten
  Liste ändert. Unser Dienst schickt dafür sofort ein eigenes Event (`event`:
  `Dart corrected`, gleiches `numThrows`), wenn eine weitere Kamera das Feld
  ändert **oder** den Punkt um mehr als 1 mm verschiebt (`REPORT_MOVE_MM`), und
  zwar nur innerhalb von ca. 0,8 s nach dem Wurf (`merge_ticks`). Danach bleiben
  `coords` eines Darts fest und ändern sich nicht mit späteren Darts.
- `segment.name` und `segment.multiplier` sind **Pflicht** (damit rechnet das Backend):

  | Treffer | `name` | `multiplier` |
  |---|---|---|
  | Single / Double / Triple | `S1`…`S20`, `D1`…`D20`, `T1`…`T20` | 1 / 2 / 3 |
  | Single Bull (25) | `SB` | 1 |
  | Bullseye (50) | `DB` | 2 |
  | Fehlwurf (Brett verfehlt) | `M<n>` (z.B. `M20`) oder `0` | **0** |

  Bulls dürfen auch als `S25`/`25`/`Bull` (Single) bzw. `D25`/`50`/`DBull`/`Bullseye`
  (Double) kommen. Das Backend normalisiert alles auf `SB`/`DB`
  (`normalize_segment` in `backend/game_logic.py`). Die Schreibweise des echten
  Dienstes ist unbestätigt (Abschnitt 6), deshalb bleibt es tolerant.
- `segment.bed` und `segment.number` werden vom Backend **nicht** gebraucht (das
  Frontend verlässt sich nicht darauf). Sie sind trotzdem sinnvoll
  mitzuliefern: `bed` ∈ `SingleInner`, `SingleOuter`, `Triple`, `Double`,
  `SingleBull`, `DoubleBull`, `Outside`; `number` = Segmentnummer (25 für Bulls).
- **`coords`:** optional, aber für die Heatmap und die virtuelle Dartscheibe
  nötig. Mitte = `0/0`, **y zeigt nach oben** (die 3 liegt unten, y < 0), normiert
  auf den Scheibenradius: **1,0 = Außenrand des Doubles**. Fehlt `coords`, zeigt
  das Frontend den Dart an der Segmentmitte und lässt ihn in der Heatmap weg.
- `bouncer`: wird nicht ausgewertet. Ein herausgesprungener Dart (Bounce-out)
  sollte **nicht** in `throws` stehen, wenn er nicht zählen soll.

### 3.6 Dienst-Zustand und Status-Punkt

Das Frontend zeigt oben links einen Punkt (Abfrage alle 5 s beim Backend).
Er entsteht aus der WebSocket-Verbindung des Backends zu deinem Dienst und aus
dem Dienst-Zustand, den das Backend aus den `state`-Events liest
(`_track_board_state` in `backend/game_logic.py`):

| Lage | Punkt |
|---|---|
| Backend nicht erreichbar | rot |
| Backend läuft, aber keine WebSocket-Verbindung zu deinem Dienst (Dienst aus, falscher Port) | gelb |
| `status: "Stopped"` oder `running: false` | rot |
| `status: "Stopping"` oder `"Starting"` | gelb |
| Verbunden, sonst alles normal (auch solange noch **kein** Event kam) | grün |

Der Dienst-Zustand wird nur aus `state`-Events gelesen. Das Feld `connected`
in den Events spielt dafür keine Rolle (es ist die Verbindung des Backends zu
deinem Dienst, die das Backend selbst misst). Beim Verbinden wird kein
Zustand mitgeschickt: bis zum ersten Event gilt der Dienst als „läuft".

### 3.7 HTTP (Kommandos)

Host und Port leitet das Backend aus `BOARD_WS_URL` ab (`ws`→`http`, `wss`→`https`).

| Endpoint | Zweck | Pflicht |
|---|---|---|
| `POST /api/v1/board/reset` | Board zurücksetzen (Takeout hängt, Zustand zurück auf `Throw`/0). Hängt am `↻`-Button im Frontend, Antwort egal, solange 2xx (Timeout 5 s) | **ja** (sonst meldet der Button einen Fehler) |
| `GET /api/v1/health` | Lebenszeichen, von Hand genutzt | optional |

Kalibrierung im Browser (Erweiterung des openautoscore-Dienstes, **nicht** Teil des Vertrags, das Scoreboard-Backend braucht sie nicht; `mock_server.py` muss sie nicht kennen):

| Endpoint | Zweck |
|---|---|
| `GET /api/v1/calibration/status` | `calibrated`, `error`, je Kamera `label20`, `hasEmpty` und je Kamera `report` (Restfehler der Ringkanten, `ok` = Kalibrierung plausibel, `refined`, `stage`, `block_err_mm`, `rot_ratio`), gemessene Ringradien (`board`) |
| `GET /api/v1/calibration/cameras/{id}/preview.mjpg` / `snapshot.jpg` | Live-Vorschau (MJPEG) bzw. letztes Bild der Kamera |
| `GET /api/v1/calibration/cameras/{id}/empty.jpg` / `overlay.jpg` | Referenzbild bzw. Ringe und Zahlen der Kalibrierung darüber; `overlay.jpg?live=1` zeichnet sie über das aktuelle Kamerabild (prüft, ob Kamera und Board noch zur Kalibrierung passen) |
| `GET /api/v1/calibration/cameras/{id}/blobs.jpg` | Diagnose: im Referenzbild erkannte grüne Blöcke (nummeriert, Anzahl, Stufe, Klick auf die 20); auch ohne gelungene Kalibrierung |
| `GET /api/v1/calibration/cameras/{id}/probe?x=&y=` | Prüfklick: `segment`, `radius_mm`, `coords` am Bildpunkt (x, y) laut Kalibrierung |
| `POST /api/v1/calibration/capture` | aktuelle Bilder als Referenz des **leeren** Boards speichern, danach neu kalibrieren |
| `POST /api/v1/calibration/run` | neu kalibrieren |
| `PUT /api/v1/calibration/cameras/{id}/device` | `{"device": "/dev/v4l/by-path/..."}`: Kamera auf ein Aufnahmegerät legen (aus `devices` in `status`; gehört es einer anderen Kamera, tauschen beide), in `config.toml` speichern, Kameras neu öffnen. Nur `--source live` |
| `PUT /api/v1/calibration/cameras/{id}/label20` | `{"x": .., "y": ..}` (Pixel im 1280×720-Bild) in `config.toml` speichern, neu kalibrieren |

Debug-Modus (ebenfalls nur openautoscore, nicht Teil des Vertrags):

| Endpoint | Zweck |
|---|---|
| `GET /api/v1/debug`, `PUT /api/v1/debug` | `{"enabled": bool}`: Journal und Bilder korrigierter Darts mitschreiben (Bilder bleiben bis dahin im Speicher) |
| `GET /api/v1/debug/messages?after=<id>` | Diagnose-Meldungen der Erkennung (Dart, fehlende Kameras mit Grund, Takeout), `{messages: [{id, time, level, text}], last, enabled}`; leer solange der Modus aus ist. Das Frontend fragt sie einmal pro Sekunde ab |
| `GET /api/v1/debug/cameras/{id}/live.jpg` | aktuelles Bild der Kamera mit Overlay (Ringe, erkannte Spitzen, fusionierter Punkt) als einzelnes JPEG; das Frontend holt es der Reihe nach neu (kein MJPEG-Strom, der eine Browser-Verbindung dauerhaft belegen würde) |
| `POST /api/v1/debug/keep` | `{"ref": ".."}`: Bilder dieses Darts sichern; Antwort `{"debug": bool, "kept": [Dateinamen]}`. Das Scoreboard-Backend ruft das bei jeder Korrektur auf und schreibt bei `debug: true` eine Zeile in `corrections.jsonl` |

Zusätzlich trägt jeder Eintrag in `throws` ein optionales Feld `ref` (Dart-Kennung, Zeitstempel plus Tick). Das Scoreboard reicht es unverändert durch; Quellen ohne `ref` (`mock_server.py`) funktionieren weiter, ihre Korrekturen werden nur nicht protokolliert.

Ohne Referenzbilder läuft der Dienst weiter, erzeugt aber keine Dart-Ereignisse (`calibrated: false`, `POST /api/v1/board/reset` antwortet 409).

CORS ist nicht nötig. Der Browser spricht den Dienst nie direkt an, nur das Backend, mit einer Ausnahme: Die Kalibrierseite lädt Vorschau und Overlay über den Proxy `/board-api` des Vite-Servers.

## 4. Beispiel-Ereignisfolgen

Alle Beispiele sind `{"type":"state","data":…}`. Hier nur `data`.

**Normale Aufnahme (T20, S5, D8):**

```jsonc
{"status":"Throw","numThrows":1,"throws":[{"coords":{"x":0.01,"y":0.61},"segment":{"bed":"Triple","multiplier":3,"name":"T20","number":20}}],"running":true}
{"status":"Throw","numThrows":2,"throws":[ /* T20 */, {"coords":{"x":-0.20,"y":0.72},"segment":{"bed":"SingleOuter","multiplier":1,"name":"S5","number":5}}],"running":true}
{"status":"Takeout","numThrows":3,"throws":[ /* T20, S5 */, {"coords":{"x":0.31,"y":-0.92},"segment":{"bed":"Double","multiplier":2,"name":"D8","number":8}}],"running":true}
{"status":"Takeout in progress","numThrows":3,"throws":[ /* wie zuvor */ ],"running":true}
{"status":"Throw","numThrows":0,"throws":[],"running":true}     // Reset: jetzt wird verrechnet
```

**Frühes Checkout nach 2 Darts (kein `Takeout`):**

```jsonc
{"status":"Throw","numThrows":1,"throws":[ /* T20 */ ]}
{"status":"Throw","numThrows":2,"throws":[ /* T20, D20 */ ]}
{"status":"Takeout in progress","numThrows":2,"throws":[ /* T20, D20 */ ]}
{"status":"Throw","numThrows":0,"throws":[]}
```

**Dienst wird beendet und startet wieder:**

```jsonc
{"status":"Stopping","numThrows":0,"throws":[],"running":false,"event":"Stopping"}
{"status":"Stopped","numThrows":0,"throws":[],"running":false,"event":"Stopped"}
{"status":"Starting","numThrows":0,"throws":[],"running":true,"event":"Starting"}
{"status":"Throw","numThrows":0,"throws":[],"running":true,"event":"Started"}
```

## 5. Aufgaben im neuen Projekt (gehören *nicht* zum Vertrag)

Die Schnittstelle ist der kleine Teil. Die eigentliche Arbeit steckt hier:

1. **Kamera-Setup und Kalibrierung:** Position der 3 Kameras, Beleuchtung, die
   Lage der Scheibe im Bild (Homographie bzw. Kalibrierung gegen die Ringe).
2. **Erkennung pro Kamera:** Dart-Spitze im Bild finden, am besten über
   Differenzbild (Brett leer vs. Brett mit Dart).
3. **Fusion:** Aus den 3 Sichten die Position auf der Scheibe bestimmen
   (Triangulation bzw. Mittelung über die Kameras), mit Plausibilitätsprüfung.
4. **Koordinate → Segment:** Mit der Geometrie der Scheibe. Die Konstanten stehen
   in `frontend/src/utils/dartboard.ts` und (für Python) in `mock_server.py`
   (`segment_at`): Reihenfolge `20,1,18,4,13,6,10,15,2,17,3,19,7,16,8,11,14,9,12,5`
   im Uhrzeigersinn ab oben, Radien (normiert, Double außen = 1): Bull `0.0374`,
   Single Bull `0.0935`, Triple `0.582–0.629`, Double `0.953–1.0`.
5. **Zustandsautomat:** `Throw`/`Takeout`/`Takeout in progress`/Reset aus dem
   Kamerabild ableiten, also Dart erkannt, Hand im Bild (Takeout läuft),
   Brett leer.
6. **Schwierige Fälle:** verdeckte Darts (Dart steckt hinter einem anderen),
   Wackler, Bounce-outs, Darts, die an anderen Darts abprallen, Hand/Arm im Bild
   (Falschauslösung), wechselndes Licht.
7. **Latenz:** Das Event sollte kurz nach dem Einschlag kommen (Größenordnung
   unter einer Sekunde), sonst wirkt das Scoreboard träge.

## 6. Verifiziert vs. Annahmen

**Verifiziert** (im Code von `scoreboard` oder im Mitschnitt des echten Dienstes):

- Pfad/Port `ws://…:3278/api/v1/stream`, Envelope `type`/`data`, die Status-Werte aus 3.4.
- Der Wechsel auf `Takeout in progress` ohne vorheriges `Takeout` nach 1-2 Darts.
- `running`, `Stopping`/`Stopped`/`Starting` steuern den Status-Punkt.
- `throws` ist kumulativ; `segment.name`/`multiplier` werden ausgewertet; Bull-Schreibweisen werden normalisiert.
- `POST /api/v1/board/reset` wird vom Backend aufgerufen; `connected`, `event`, `bouncer`, `bed` und `number` werden vom Backend nicht ausgewertet.
- `motion_state`, `cam_stats`, `stats` kamen im Mitschnitt nie bzw. werden ignoriert.

**Offen / unbestätigt** (laut README bzw. Beobachtung, am echten Board nachprüfen):

- Die echten `bed`-Namen für Triple, Double und Bull sind nicht mitgeschnitten.
  Zu sehen waren nur `SingleInner` und `Outside`.
- Wie das echte Board Bulls meldet (`S25`/`D25`, `25`/`50` oder `Bull`).
- Ob `coords` 1,0 genau am Außenrand des Doubles liegt (plausibel, nie am Rand geprüft).
- Wie das echte Board mit `bouncer: true` umgeht (im Mitschnitt war `connected` immer `true`).
- Ob das Backend ein erstes `Throw`/0 vom Dienst nach dem Verbinden erwartet
  (es braucht keins, ein zusätzliches ist harmlos).

## 7. Abnahme: mit dem testen, was schon da ist

Du brauchst kein Board, um die Schnittstelle zu prüfen:

- **`mock_server.py`** ist die ausführbare Referenz des Vertrags: derselbe WebSocket,
  dieselben Events, inkl. realistischer `coords`. `python3 mock_server.py --game 501 --players 2`
  spielt ein ganzes Match. Dein Dienst muss für das Backend nicht unterscheidbar davon sein.
- **`record.py`** schneidet echte Sitzungen des Board-Dienstes als JSONL mit
  (`BOARD_WS_URL=ws://<ip>:3278/api/v1/stream python record.py`). Das ist dein
  Goldstandard: gleiche Würfe → gleiche Event-Folge. Mit Enter lassen sich
  Markierungen setzen.
- **`listener.py`** ist der kleinste Konsument und gibt Trigger auf der
  Konsole aus (`WURF 1/2/3`, `Take-out Mode AKTIV`, `Pfeile entfernt`).

**Checkliste (alles mit `BOARD_WS_URL` auf deinen Dienst):**

- [ ] `listener.py` zeigt für 3 Darts `WURF 1`, `WURF 2`, `WURF 3` + `Alle 3 geworfen`.
- [ ] Backend gestartet: Status-Punkt im Frontend wird grün.
- [ ] Match starten, 3 Darts: der Score aktualisiert sich nach **jedem** Dart live.
- [ ] Pfeile ziehen + Reset: die Aufnahme wird committet, der nächste Spieler ist dran.
- [ ] Checkout mit 2 Darts (kein `Takeout` davor) wird korrekt committet.
- [ ] `↻` im Frontend gibt keinen Fehler (`POST /api/v1/board/reset` antwortet 2xx).
- [ ] Dienst beenden/starten: Punkt wechselt rot → gelb → grün.
- [ ] Nach dem Match zeigt die Heatmap Treffer an plausiblen Stellen (`coords` stimmen, y nach oben).

## 8. PoC-Plan in Stufen

Jede Stufe hat ein klares Erfolgskriterium, damit du weißt, wann sie fertig ist.

| Stufe | Inhalt | Erfolgskriterium |
|---|---|---|
| 1 | Schnittstelle ohne Kameras: ein Skript spielt feste Würfe (wie `mock_server.py`) | `scoreboard` läuft damit komplett; Checkliste aus Abschnitt 7 erfüllt |
| 2 | **Eine** Kamera: Brett-Kalibrierung und Erkennung einzelner Darts | Mit 30 geworfenen Darts: Anteil der richtig erkannten Segmente messen und festhalten |
| 3 | Drei Kameras fusionieren | Genauigkeit klar besser als eine Kamera; verdeckte Darts werden meist erkannt |
| 4 | Zustandsautomat aus dem Bild (Dart erkannt, Takeout, Brett leer) | Eine Aufnahme läuft ohne manuellen Eingriff durch, auch mit Hand im Bild |
| 5 | Vergleich mit einem anderen System: beide parallel mitschneiden (`record.py`) | Anteil identischer Würfe und typische Fehler dokumentiert; Entscheidung: weiter zum Prototyp oder nicht |

## 9. Übergabe an das neue Projekt (historisch)

Die Übergabe ist erledigt, beide Teile liegen im selben Repo. Die Liste zeigt, was damals relevant war (Pfade jetzt unter `scoreboard/`):

| Datei | Warum |
|---|---|
| `poc_backend.md` | dieses Dokument (der Vertrag) |
| `mock_server.py` | ausführbare Referenz; `segment_at`/`throw_at` sind fertige Geometrie |
| `record.py` | echte Sitzungen als Goldstandard mitschneiden |
| `listener.py` | minimaler Konsument zum schnellen Prüfen |
| `frontend/src/utils/dartboard.ts` | Scheibengeometrie (Reihenfolge, Radien, `segmentAt`) |
| README, Abschnitt „Board-Protokoll" | Beobachtungen am echten Dienst |
