"""FastAPI backend: connects to the board (or mock) WebSocket, tracks
live x01 game state, and pushes updates to the browser over /ws/live.
"""
from __future__ import annotations

import asyncio
import datetime
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import board_client, debug_log, persistence
from .db import init_db, session_scope
from .game_logic import MatchRunner
from .models import Match, Player
from .routers import matches as matches_router
from .routers import players as players_router
from .routers import tournaments as tournaments_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

runner = MatchRunner(start_score=501)


class ConnectionManager:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, message: dict) -> None:
        dead = []
        for client in list(self.clients):
            try:
                await client.send_json(message)
            except Exception:
                dead.append(client)
        for client in dead:
            self.clients.discard(client)


manager = ConnectionManager()

VALID_NAMES = {"SB", "DB", "0"} | {f"{p}{n}" for p in "SDT" for n in range(1, 21)}


class BoardPoint(BaseModel):
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)


_background: set[asyncio.Task] = set()  # laufende Debug-Protokolle (sonst raeumt der GC Tasks ab)


class ThrowCorrection(BaseModel):
    index: int
    name: str
    multiplier: int
    coords: BoardPoint | None = None


async def emit(message: dict) -> None:
    """Single funnel for every message MatchRunner produces: persist the
    ones that matter (leg/match completion), then broadcast all of them to
    connected browsers."""
    if message["type"] == "leg_completed":
        persistence.persist_leg(message)
    elif message["type"] == "match_completed":
        persistence.persist_match_completion(message)
    await manager.broadcast(message)


async def emit_all(messages: list[dict]) -> None:
    for message in messages:
        await emit(message)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(board_client.run(runner, emit))
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(players_router.router)
app.include_router(matches_router.router)
app.include_router(tournaments_router.router)


@app.get("/api/live/current")
async def get_current() -> dict:
    return runner.snapshot()


@app.post("/api/live/config")
async def configure(start_score: int = 501) -> dict:
    if runner.match_active:
        raise HTTPException(status_code=409, detail="Ein Match läuft bereits")
    snapshot = runner.configure(start_score)
    await emit(snapshot)
    return snapshot


@app.post("/api/live/correct-throw")
async def correct_throw(correction: ThrowCorrection) -> dict:
    if correction.name not in VALID_NAMES or correction.multiplier not in (0, 1, 2, 3):
        raise HTTPException(status_code=422, detail="Ungueltiges Segment")
    snapshot = runner.correct_throw(
        correction.index,
        correction.name,
        correction.multiplier,
        correction.coords.model_dump() if correction.coords else None,
    )
    if snapshot is None:
        raise HTTPException(status_code=409 if runner.match_finished else 422, detail="Keine Korrektur moeglich")
    if runner.last_correction:
        _background.add(task := asyncio.create_task(debug_log.record_correction(runner.last_correction)))
        task.add_done_callback(_background.discard)
    await emit(snapshot)
    return snapshot


@app.post("/api/live/commit-takeout")
async def commit_takeout() -> dict:
    messages = runner.commit_takeout()
    if not messages:
        raise HTTPException(status_code=409, detail="Kein laufendes Match")
    await emit_all(messages)
    return messages[-1]


@app.post("/api/live/undo-visit")
async def undo_visit() -> dict:
    """Letzte Aufnahme zuruecknehmen (#43): der vorige Spieler ist wieder dran, seine Darts
    sind korrigierbar, gewertet wird neu ueber commit-takeout."""
    snapshot = runner.undo_last_visit()
    if snapshot is None:
        raise HTTPException(
            status_code=409,
            detail="Zurücknehmen geht nur im laufenden Leg und erst, wenn die Darts der laufenden Aufnahme gezogen sind",
        )
    await emit(snapshot)
    return snapshot


@app.post("/api/live/reset-board")
async def reset_board() -> dict:
    try:
        await board_client.reset_board()
    except Exception as e:
        log.warning("Board-Reset fehlgeschlagen: %s", e)
        raise HTTPException(status_code=502, detail=f"Board-Reset fehlgeschlagen: {e}")
    return {"ok": True}


@app.post("/api/matches/{match_id}/start")
async def start_match(match_id: int) -> dict:
    if runner.match_active:
        raise HTTPException(status_code=409, detail="Es läuft bereits ein Match")

    with session_scope() as session:
        match = session.get(Match, match_id)
        if match is None:
            raise HTTPException(status_code=404, detail="Match nicht gefunden")
        if match.status != "scheduled":
            raise HTTPException(status_code=409, detail="Match ist nicht mehr startbar")

        sides: list[list[tuple[int | None, str]]] = [[] for _ in range(match.side_count)]
        for p in match.participants:
            player = session.get(Player, p.player_id)
            sides[p.side_index].append((player.id, player.name))

        match.status = "in_progress"
        match.started_at = datetime.datetime.now(datetime.timezone.utc)
        (
            match_id_,
            mode,
            cricket_cutthroat,
            start_score,
            x01_in,
            x01_out,
            legs_to_win,
            sets_to_win,
            is_tournament_match,
            bull_out,
        ) = (
            match.id,
            match.mode,
            match.cricket_cutthroat,
            match.x01_start_score,
            match.x01_in,
            match.x01_out,
            match.legs_to_win,
            match.sets_to_win,
            match.tournament_match_id is not None,
            match.bull_out,
        )

    snapshot = runner.load_match(
        match_id=match_id_,
        mode=mode,
        sides=sides,
        start_score=start_score,
        x01_in=x01_in,
        x01_out=x01_out,
        legs_to_win=legs_to_win,
        sets_to_win=sets_to_win,
        cricket_cutthroat=cricket_cutthroat,
        tournament_match=is_tournament_match,
        bull_out=bull_out,
    )
    await emit(snapshot)
    return snapshot


@app.post("/api/matches/{match_id}/abort")
async def abort_match(match_id: int) -> dict:
    if not runner.match_active or runner.match_id != match_id:
        raise HTTPException(status_code=409, detail="Dieses Match läuft gerade nicht")

    with session_scope() as session:
        match = session.get(Match, match_id)
        if match is not None:
            match.status = "aborted"
            match.completed_at = datetime.datetime.now(datetime.timezone.utc)

    snapshot = runner.abort_match()
    await emit(snapshot)
    return snapshot


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket) -> None:
    await manager.connect(websocket)
    await websocket.send_json(runner.snapshot())
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


if os.environ.get("SCOREBOARD_STATIC_DIR"):  # gebautes Frontend (Windows-Programm), muss nach allen Routen kommen
    from . import static_serve

    static_serve.install(app, os.environ["SCOREBOARD_STATIC_DIR"])
