"""Debug-Modus: Korrekturen im Frontend als Testfaelle festhalten.

Jede Korrektur eines erkannten Darts (`ref` aus dem Board-Event) geht an den Erkennungsdienst
(`POST /api/v1/debug/keep`): ist dessen Debug-Modus an, sichert er die Bilder dieses Darts. Dann haengt das Backend eine
Zeile an `corrections.jsonl`, die scripts/corrections.py (`--corrections`) mit dem Journal der Erkennung ueber `ref`
zusammenfuehrt. Ist der Modus aus oder der Dienst nicht erreichbar, passiert nichts - die Korrektur im Spiel
funktioniert unabhaengig davon."""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
import os
import urllib.request
from pathlib import Path

from . import board_client

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CORRECTIONS_PATH = Path(os.environ.get("SCOREBOARD_CORRECTIONS_PATH") or ROOT / "frames/live/corrections.jsonl")


def _keep(ref: str) -> dict:
    req = urllib.request.Request(
        board_client.board_http_url("/api/v1/debug/keep"),
        data=json.dumps({"ref": ref}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=3) as res:
        return json.loads(res.read())


async def record_correction(record: dict) -> None:
    """record: {index, ref (oder None), detected, corrected, multiplier, coords}."""
    try:
        answer = await asyncio.to_thread(_keep, record.get("ref") or "")
        if not answer.get("debug"):
            return
        line = {**record, "time": datetime.datetime.now().isoformat(timespec="seconds"), "images": answer.get("kept", [])}
        CORRECTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with CORRECTIONS_PATH.open("a") as f:
            f.write(json.dumps(line) + "\n")
    except Exception:  # noqa: BLE001 - Debug darf das Spiel nie stoeren
        log.warning("Korrektur nicht protokolliert", exc_info=True)
