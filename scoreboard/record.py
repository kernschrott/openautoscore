"""Schneidet alle Nachrichten des Board-Dienstes roh mit (inkl. cam_stats/stats)
in eine JSONL-Datei - Grundlage fuer die Board-Zustaende im Status-Punkt.

Aufruf: BOARD_WS_URL=ws://<host>:3278/api/v1/stream python record.py [ausgabe.jsonl]
Mit Enter im Terminal laesst sich eine Markierung setzen (z.B. "Board aus"),
damit die Schritte im Mitschnitt wiederzufinden sind. Ctrl+C beendet.
"""

import asyncio
import json
import os
import sys
import time
from collections import Counter

import websockets

WS_URL = os.environ.get("BOARD_WS_URL", "ws://localhost:3278/api/v1/stream")
OUT = sys.argv[1] if len(sys.argv) > 1 else f"mitschnitt-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"

counts: Counter = Counter()


def write(f, kind: str, payload) -> None:
    f.write(json.dumps({"t": time.time(), "kind": kind, "payload": payload}, ensure_ascii=False) + "\n")
    f.flush()


async def marks(f) -> None:
    loop = asyncio.get_running_loop()
    while True:
        label = await loop.run_in_executor(None, sys.stdin.readline)
        if not label:
            return
        label = label.strip() or "marke"
        write(f, "mark", label)
        print(f">>> Markierung: {label}")


async def record(f) -> None:
    print(f"Verbinde mit {WS_URL} -> {OUT}")
    async for ws in websockets.connect(WS_URL):
        write(f, "connected", WS_URL)
        print("Verbunden.")
        try:
            async for message in ws:
                try:
                    event = json.loads(message)
                except json.JSONDecodeError:
                    write(f, "invalid", message if isinstance(message, str) else repr(message))
                    continue
                write(f, "message", event)
                key = event.get("type", "?")
                if key == "state":
                    key += f":{event.get('data', {}).get('status', '?')}"
                counts[key] += 1
        except websockets.ConnectionClosed as e:
            write(f, "closed", str(e))
            print(f"Getrennt ({e}). Reconnect ...")
        except Exception as e:  # noqa: BLE001 - alles mitschneiden
            write(f, "error", repr(e))
            print(f"Fehler: {e!r}")


async def main() -> None:
    with open(OUT, "a", encoding="utf-8") as f:
        task = asyncio.create_task(marks(f))
        try:
            await record(f)
        finally:
            task.cancel()
            print("Gesehene Typen:", dict(counts))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
