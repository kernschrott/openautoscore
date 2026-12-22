# openautoscore

Eigenes Board-Backend für Dart: 3 Kameras → Dart-Erkennung → WebSocket/HTTP-Dienst, den das Scoreboard in `scoreboard/` nutzt (`BOARD_WS_URL`). Start, Kalibrierung und Entwicklungsablauf: `README.md` (nicht duplizieren, dort pflegen), Windows-Build: `packaging/README.md`, offene Aufgaben als Issues. Schnittstellenvertrag: `poc_backend.md` (Quelle der Wahrheit für Events/Status). Priorität ist die Erkennung; das Scoreboard liegt seit der Migration in `scoreboard/` (Historie per subtree übernommen).

## Verwandte Projekte
- `scoreboard/` (im Repo): das Scoreboard (Backend FastAPI, Frontend Vite). Konsument des Dienstes. Hilfsprogramme: `listener.py` (minimaler Konsument), `mock_server.py` (Referenz des Vertrags), `record.py`.
- `dartscam-sim`: spielt drei aufgenommene Videos als virtuelle Kameras `/dev/video20–22` (v4l2loopback, Endlosschleife von 137 s mit 10 Runden). Deren `README.md` beschreibt den Aufbau. `*_bad.mkv` dort sind fehlerhaft und werden nicht benutzt.

## Code
- `openautoscore/calib.py`: Kalibrierung je Kamera (Homographie Bild → Boardebene in mm) aus den grünen Doppel-/Triple-Blöcken im leeren Referenzbild, danach Board vermessen (`measure_board` setzt das modulweite `BOARD`, die Ringradien) und Kamera an die Ringkanten angepasst (`refine`); beides in `config.calibrate_all()`. `score()` und `segment_info()` werten mit `BOARD` (Format des Vertrags, y nach oben, 1,0 = 170 mm, bleibt fest). Alte Journale/Debug-Bilder (bis 04.10. 15:11) wurden mit `calibrate_all(refined=False)` und Normradien geschrieben.
- `openautoscore/detect.py`, `throws.py`: Dartspitzen aus Differenzbildern, stabile Phasen, Dartachse je Kamera (`dart_axis`), Schnitt der Achsen (`intersect_axes`, ab 3 Kameras `intersect_consistent`: eine Achse, die nicht zu ihrer eigenen Spitze passt, wird weggelassen), Mehrheit der Felder (`fuse_vote`). Achtung: `fuse` (Cluster für `evaluate.py`) ist etwas anderes.
- `openautoscore/tracker.py`: Zustandsautomat (`Throw`, `Takeout` beim 3. Dart, `Takeout in progress`, Reset), Fusion in `_fuse`, optional Journal und Debug-Bilder. Zeit = Anzahl `push()`-Aufrufe (10 Hz), nicht Uhrzeit. "Board leer" (`empty_diff`, Takeout-Ende und `settled`) zählt nur im Boardbereich (`board_mask`, 200 mm): Hintergrund und Raumlicht schwanken sonst und das Takeout endet nie. `openautoscore/diag.py`: reine Beobachtung, warum eine Kamera einen Dart nicht gemeldet hat (Journal `diag`, Debug-Panel); darf das Erkennungsverhalten nie ändern (Test `tests/test_diag.py`).
- `openautoscore/service.py` + `config.py`: aiohttp-Dienst; Kameras, Port und `label20` in `config.toml`. Quellen: `live` (V4L2) und `replay` (Simulator-Videos aus `frames/truth.json["clip_dir"]`).
- `scripts/replay_check.py`: **die maßgebliche Prüfung** (Zustandsautomat über alle Videos gegen `frames/truth.json`). `track.py` und `evaluate.py` sind einfachere Vorstufen. `setup_cameras.py` für Referenzbilder und Kalibrierungs-Overlays. `ws_client.py` zeigt die Events. `offline_eval.py`: Testbank, rechnet die Erkennung mit dem aktuellen Code über alle gesammelten Darts neu (je Match, `--save`/`--compare`). `corrections.py`: **maßgeblich für den Live-Betrieb** (Korrekturen aus einer DB-Kopie von scoreboard gegen `frames/live/journal.jsonl`, oder mit `--corrections frames/live/corrections.jsonl` aus dem Debug-Modus des Frontends, Zuordnung über `ref`).

## Daten
- `frames/empty/`: Referenzbilder des **leeren** Boards, kameraspezifisch und **nicht im Repo** (in `.gitignore`). Auf jedem Rechner mit `scripts/setup_cameras.py --capture` selbst aufnehmen; ohne sie startet die Erkennung nicht. Hängen die Kameras anders oder ändert sich das Licht: neu aufnehmen.
- `frames/truth.json`: Wahrheit je Runde (Mengen, Reihenfolge unbekannt). Von Hand beschriftet bzw. bestätigt, **nie ohne Rückfrage ändern**. Der Projektinhaber reicht weitere Trainingsdaten nach.
- `frames/live/cases.jsonl`: Wahrheit aus den Frontend-Korrekturen je Dart (Testbank), wie `truth.json` nicht ohne Rückfrage ändern, nur anhängen.
- `frames/live/` (Journal, Debug-Bilder vorher|nachher je Kamera und Dart, `cases.jsonl`, DB-Kopie), `frames/clips/` und `calibration_check/` sind lokal (in `.gitignore`).

## Regeln und Stolpersteine
- **Messung ehrlich halten:** `replay_check.py` zählt auch erkannte Darts ohne Gegenstück. Schwellwerte (`rise`, `hand_delta`, `min_still`, `merge_ticks`) wurden auf nur 29 Darts abgestimmt, nicht weiter an dieser Menge optimieren. Eine Änderung an der Erkennung gilt erst, wenn sie auf Daten besser ist, an denen sie nicht gefunden wurde (mindestens zwei getrennte Datensätze, danach live bestätigen; Arbeitsweise in der README).
- Keine Videos, `config.toml` anderer Projekte, `api_key` oder `calibration.json` von Fremdprojekten committen.
