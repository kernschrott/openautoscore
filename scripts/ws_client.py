"""Minimaler Konsument (wie listener.py): gibt die state-Events des Dienstes aus.
Aufruf: python scripts/ws_client.py [ws://127.0.0.1:3278/api/v1/stream] [Sekunden] [--reset-after N]"""
import asyncio
import json
import sys
import time

import aiohttp

args = [a for a in sys.argv[1:] if not a.startswith("--")]
url = args[0] if args else "ws://127.0.0.1:3278/api/v1/stream"
seconds = float(args[1]) if len(args) > 1 else 60
reset_after = int(sys.argv[sys.argv.index("--reset-after") + 1]) if "--reset-after" in sys.argv else None


async def main():
    t0 = time.monotonic()
    n = 0
    async with aiohttp.ClientSession() as s:
        async with s.ws_connect(url) as ws:
            print("verbunden")
            while time.monotonic() - t0 < seconds:
                try:
                    msg = await ws.receive(timeout=1)
                except asyncio.TimeoutError:
                    continue
                if msg.type != aiohttp.WSMsgType.TEXT:
                    break
                d = json.loads(msg.data)
                if d["type"] != "state":
                    continue
                st = d["data"]
                n += 1
                print(f"{time.monotonic() - t0:5.1f}s {st['status']:<20} n={st['numThrows']} {st.get('event', ''):<16}"
                      f" {[t['segment']['name'] for t in st['throws']]}")
                if reset_after and n == reset_after:
                    http = url.replace("ws://", "http://").replace("/api/v1/stream", "/api/v1/board/reset")
                    async with s.post(http) as r:
                        print("POST /api/v1/board/reset ->", r.status)


asyncio.run(main())
