import asyncio
import json
import logging
import os
import websockets

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

#WS_URL = os.environ.get("BOARD_WS_URL", "ws://192.0.2.10:3278/api/v1/stream")

#testing mit Mockserver
WS_URL = os.environ.get("BOARD_WS_URL", "ws://localhost:3278/api/v1/stream")

IGNORED_TYPES = {"cam_stats", "stats"}


class GameState:
    def __init__(self):
        self.takeout_active = False
        self.darts_on_board = 0


state = GameState()


def handle_state_event(data: dict):
    status = data.get("status", "")
    num_throws = data.get("numThrows", 0)
    throws = data.get("throws", [])

    if status == "Throw" and num_throws > 0:
        segment = throws[-1]["segment"] if throws else {}
        log.info("WURF %d: %s (Multiplier: %d)", num_throws, segment.get("name", "?"), segment.get("multiplier", 1))

    elif status == "Takeout" and num_throws == 3:
        segment = throws[-1]["segment"] if throws else {}
        log.info("WURF 3: %s (Multiplier: %d)", segment.get("name", "?"), segment.get("multiplier", 1))
        log.info(">>> TRIGGER: Alle 3 Pfeile geworfen! <<<")

    elif status == "Takeout in progress" and not state.takeout_active:
        state.takeout_active = True
        log.info(">>> TRIGGER: Take-out Mode AKTIV <<<")

    elif status == "Throw" and num_throws == 0 and state.takeout_active:
        state.takeout_active = False
        log.info(">>> TRIGGER: Pfeile entfernt – bereit für nächsten Spieler <<<")


def handle_motion_state(data: dict):
    darts = data.get("darts", 0)
    if darts == 3 and state.darts_on_board < 3:
        log.info(">>> TRIGGER: Alle 3 Pfeile geworfen! (motion fallback) <<<")
    state.darts_on_board = darts


def handle_event(event: dict):
    event_type = event.get("type")
    data = event.get("data", {})

    if event_type in IGNORED_TYPES:
        return

    if event_type == "state":
        handle_state_event(data)
    elif event_type == "motion_state":
        handle_motion_state(data)


async def listen():
    log.info("Verbinde mit %s ...", WS_URL)
    async for ws in websockets.connect(WS_URL):
        try:
            log.info("Verbunden. Warte auf Events ...")
            async for message in ws:
                try:
                    event = json.loads(message)
                except json.JSONDecodeError:
                    log.warning("Ungültiges JSON: %s", message)
                    continue
                handle_event(event)
        except websockets.ConnectionClosed as e:
            log.warning("Verbindung getrennt (%s). Reconnect ...", e)


if __name__ == "__main__":
    asyncio.run(listen())
