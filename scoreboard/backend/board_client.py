"""Connects to the board (or mock) WebSocket and feeds raw events into a
MatchRunner, broadcasting the derived messages to connected frontend clients.

Mirrors listener.py's reconnect loop (`async for ws in websockets.connect(...)`
retries forever with backoff) but drives game_logic.MatchRunner instead of
just logging.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.request
from urllib.parse import urlsplit, urlunsplit
from typing import Awaitable, Callable

import websockets

from .game_logic import MatchRunner

log = logging.getLogger(__name__)

WS_URL = os.environ.get("BOARD_WS_URL", "ws://localhost:3278/api/v1/stream")
IGNORED_TYPES = {"cam_stats", "stats"}

BroadcastFn = Callable[[dict], Awaitable[None]]


def board_http_url(path: str) -> str:
    """HTTP-Endpoint des Boards, abgeleitet aus WS_URL (`ws`->`http`, `wss`->`https`)."""
    parts = urlsplit(WS_URL)
    scheme = "https" if parts.scheme == "wss" else "http"
    return urlunsplit((scheme, parts.netloc, path, "", ""))


def reset_url() -> str:
    """HTTP-Endpoint des Boards (`POST /api/v1/board/reset`)."""
    return board_http_url("/api/v1/board/reset")


def _post_reset() -> None:
    req = urllib.request.Request(reset_url(), method="POST")
    with urllib.request.urlopen(req, timeout=5):
        pass


async def reset_board() -> None:
    """Loest am Board einen Reset aus (wie `curl -X POST .../api/v1/board/reset`)."""
    await asyncio.to_thread(_post_reset)


async def run(runner: MatchRunner, broadcast: BroadcastFn) -> None:
    log.info("Verbinde mit %s ...", WS_URL)
    async for ws in websockets.connect(WS_URL):
        try:
            log.info("Verbunden. Warte auf Events ...")
            await broadcast(runner.set_connected(True))
            async for message in ws:
                try:
                    event = json.loads(message)
                except json.JSONDecodeError:
                    log.warning("Ungueltiges JSON: %s", message)
                    continue
                if event.get("type") in IGNORED_TYPES:
                    continue
                for out_message in runner.handle_event(event):
                    await broadcast(out_message)
        except websockets.ConnectionClosed as e:
            log.warning("Verbindung getrennt (%s). Reconnect ...", e)
            await broadcast(runner.set_connected(False))
