"""Shared fixtures and helpers: drive a MatchRunner with the same raw
`state` events the board (or mock_server.py) would send, so tests
read like a real visit: wirf("T20"), wirf("D16"), takeout(), reset().
"""
from __future__ import annotations

import os
import tempfile

# Never touch the real scoreboard.db - must be set before backend.db is imported.
os.environ.setdefault("SCOREBOARD_DB_PATH", os.path.join(tempfile.gettempdir(), "scoreboard-test.db"))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.db import Base
from backend.game_logic import MatchRunner


def segment(name: str) -> dict:
    """'T20' -> {'name': 'T20', 'multiplier': 3}; also 'SB', 'DB', '0' (miss)."""
    if name == "SB":
        return {"name": "SB", "multiplier": 1}
    if name == "DB":
        return {"name": "DB", "multiplier": 2}
    if name == "0":
        return {"name": "0", "multiplier": 0}
    if name in ("25", "50"):  # alternative bull spellings some boards send
        return {"name": name, "multiplier": 1 if name == "25" else 2}
    return {"name": name, "multiplier": {"S": 1, "D": 2, "T": 3}[name[0]]}


class Board:
    """Mimics the board's event sequence for one visit (see mock_server.py):
    'Throw' for darts 1-2, 'Takeout' for dart 3, then 'Takeout in progress'
    and finally the 'Throw numThrows=0' reset that commits the visit."""

    def __init__(self, runner: MatchRunner):
        self.runner = runner
        self.throws: list[dict] = []
        self.messages: list[dict] = []

    def _send(self, status: str) -> list[dict]:
        event = {"type": "state", "data": {"status": status, "numThrows": len(self.throws), "throws": list(self.throws)}}
        out = self.runner.handle_event(event)
        self.messages.extend(out)
        return out

    def wirf(self, *names: str) -> None:
        for name in names:
            self.throws.append({"segment": segment(name)})
            self._send("Takeout" if len(self.throws) == 3 else "Throw")

    def takeout(self) -> None:
        # Like the real board: "Takeout" only follows the 3rd dart (sent by
        # wirf); pulling after 1-2 darts goes straight to "Takeout in progress".
        self._send("Takeout in progress")

    def reset(self) -> list[dict]:
        self.throws = []
        return self._send("Throw")

    def visit(self, *names: str) -> list[dict]:
        """Complete visit: throw, takeout, reset (= commit). Returns the
        messages produced by the commit."""
        self.wirf(*names)
        self.takeout()
        return self.reset()

    def of_type(self, msg_type: str) -> list[dict]:
        return [m for m in self.messages if m["type"] == msg_type]


def solo(*names: str) -> list[list[tuple[int | None, str]]]:
    return [[(i + 1, n)] for i, n in enumerate(names)]


@pytest.fixture
def runner() -> MatchRunner:
    return MatchRunner(start_score=501)


@pytest.fixture
def board(runner: MatchRunner) -> Board:
    return Board(runner)


def start_x01(
    runner: MatchRunner,
    start: int = 501,
    sides=None,
    legs: int = 1,
    sets: int = 1,
    x01_in: str = "straight",
    x01_out: str = "double",
) -> dict:
    return runner.load_match(
        match_id=1,
        mode="x01",
        sides=sides or solo("Anna", "Ben"),
        start_score=start,
        legs_to_win=legs,
        sets_to_win=sets,
        x01_in=x01_in,
        x01_out=x01_out,
    )


def start_cricket(runner: MatchRunner, sides=None, cutthroat: bool = False, legs: int = 1) -> dict:
    return runner.load_match(
        match_id=1,
        mode="cricket",
        sides=sides or solo("Anna", "Ben"),
        start_score=0,
        legs_to_win=legs,
        sets_to_win=1,
        cricket_cutthroat=cutthroat,
    )


@pytest.fixture
def db_session():
    """Throwaway in-memory SQLite database per test."""
    from backend import models  # noqa: F401  (registers models on Base.metadata)

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
