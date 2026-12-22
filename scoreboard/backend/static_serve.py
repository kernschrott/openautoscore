"""Gebautes Frontend ausliefern (statt Vite-Dev-Server) und `/board-api/*` an den Erkennungsdienst weiterreichen.
Nur aktiv mit SCOREBOARD_STATIC_DIR (setzt der Windows-Launcher); in der Entwicklung macht das der Vite-Proxy
(vite.config.ts)."""
from __future__ import annotations

import aiohttp
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import board_client

# Hop-by-hop-Header werden nicht weitergegeben
_SKIP = {"connection", "keep-alive", "transfer-encoding", "content-length", "content-encoding", "host"}


def install(app: FastAPI, static_dir: str) -> None:
    @app.api_route("/board-api/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def board_proxy(path: str, request: Request) -> StreamingResponse:
        """/board-api/x -> Erkennungsdienst /api/v1/x (auch der MJPEG-Strom der Kameravorschau)."""
        url = board_client.board_http_url(f"/api/v1/{path}")
        session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=3))
        try:
            upstream = await session.request(request.method, url, params=request.query_params,
                                             data=await request.body() or None,
                                             headers={"Content-Type": request.headers.get("content-type", "")}
                                             if request.headers.get("content-type") else None)
        except aiohttp.ClientError:
            await session.close()
            return StreamingResponse(iter([b'{"detail": "Erkennungsdienst nicht erreichbar"}']), status_code=502,
                                     media_type="application/json")

        async def body():
            try:
                async for chunk in upstream.content.iter_any():
                    yield chunk
            finally:
                upstream.release()
                await session.close()

        headers = {k: v for k, v in upstream.headers.items() if k.lower() not in _SKIP}
        return StreamingResponse(body(), status_code=upstream.status, headers=headers)

    # zuletzt: faengt alles ab, was keine API ist (html=True liefert index.html fuer "/")
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
