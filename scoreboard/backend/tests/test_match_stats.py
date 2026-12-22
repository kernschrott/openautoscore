"""GET /api/matches/{id}/stats: Statistik aus persistierten Legs/Visits."""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from fastapi import HTTPException

from backend import persistence
from backend.models import Match, MatchParticipant, Player
from backend.routers import matches

from .conftest import Board, start_cricket, start_x01


@pytest.fixture
def db(db_session, monkeypatch):
    @contextmanager
    def fake_scope():
        yield db_session
        db_session.flush()  # wie das Commit in session_scope; die Test-Session hat autoflush=False

    monkeypatch.setattr(matches, "session_scope", fake_scope)
    monkeypatch.setattr(persistence, "session_scope", fake_scope)
    return db_session


def _make_match(db, mode="x01", sides=((1,), (2,)), **kw) -> Match:
    for pid in {p for side in sides for p in side}:
        db.add(Player(id=pid, name=f"P{pid}"))
    match = Match(id=1, mode=mode, side_count=len(sides), team_mode=any(len(s) > 1 for s in sides), **kw)
    db.add(match)
    db.flush()
    for side_idx, side in enumerate(sides):
        for slot, pid in enumerate(side):
            db.add(MatchParticipant(match_id=1, player_id=pid, side_index=side_idx, slot_index=slot))
    db.flush()
    return match


def _persist(board: Board) -> None:
    for msg in board.of_type("leg_completed"):
        persistence.persist_leg(msg)


def test_x01_stats_and_legs(db, runner, board):
    _make_match(db, x01_start_score=101)
    start_x01(runner, start=101)
    board.visit("T20", "T20", "T20")  # Anna: 180 > 101 -> Bust (0 Punkte)
    board.visit("S20", "S20", "S20")  # Ben: 60 -> 41
    board.visit("S20", "S1", "SB")    # Anna: 46 -> 55
    board.visit("S1", "S1", "S1")     # Ben: 3 -> 38
    board.visit("S5", "S10", "D20")   # Anna: 55 -> 0, Checkout
    _persist(board)

    out = matches.get_match_stats(1)

    assert out["match"]["id"] == 1
    assert [s["players"][0]["name"] for s in out["sides"]] == ["P1", "P2"]
    anna, ben = out["players"]
    assert (anna["player_id"], ben["player_id"]) == (1, 2)
    # Anna: 0 + 46 + 55 = 101 Punkte in 9 Darts -> 33.67
    assert anna["three_dart_avg"] == 33.67
    assert anna["busts"] == 1
    assert anna["best_finish"] == 55
    assert anna["legs_won"] == 1
    assert anna["best_leg_darts"] == 9
    assert ben["three_dart_avg"] == 31.5  # 63 Punkte in 6 Darts
    assert ben["legs_won"] == 0 and ben["best_finish"] == 0

    (leg,) = out["legs"]
    assert leg["winner_side_index"] == 0 and leg["checkout_score"] == 55
    visits = leg["visits"]
    assert [v["visit_number"] for v in visits] == [1, 2, 3, 4, 5]
    assert visits[0]["is_bust"] and visits[0]["visit_score"] == 0
    assert visits[4]["is_checkout"] and visits[4]["score_after"] == 0
    assert visits[1]["throws"][0]["segment"]["name"] == "S20"


def test_180_and_score_bands(db, runner, board):
    _make_match(db, x01_start_score=501)
    start_x01(runner, start=501)
    board.visit("T20", "T20", "T20")  # Anna 180 -> 321
    board.visit("T20", "S20", "S20")  # Ben 100 -> 401
    board.visit("T20", "T20", "S20")  # Anna 140 -> 181
    board.visit("S1", "S1", "S1")     # Ben 3 -> 398
    board.visit("T20", "T20", "S1")   # Anna 121 -> 60
    board.visit("S1", "S1", "S1")     # Ben 3 -> 395
    board.visit("S20", "D20")         # Anna 60 -> 0, Checkout mit 2 Darts
    _persist(board)

    anna, ben = matches.get_match_stats(1)["players"]
    assert (anna["count_180"], anna["count_140"], anna["count_100"]) == (1, 1, 1)  # 121 zählt als 100+
    assert (ben["count_180"], ben["count_140"], ben["count_100"]) == (0, 0, 1)
    assert anna["best_finish"] == 60
    # First 9: Annas drei erste Aufnahmen 180 + 140 + 121 = 441 in 9 Darts
    assert anna["first9_avg"] == 147.0


def test_team_stats_per_player(db, runner, board):
    _make_match(db, sides=((1, 2), (3, 4)), x01_start_score=101)
    runner.load_match(
        match_id=1,
        mode="x01",
        sides=[[(1, "P1"), (2, "P2")], [(3, "P3"), (4, "P4")]],
        start_score=101,
        legs_to_win=1,
        sets_to_win=1,
    )
    board.visit("S20", "S20", "S20")  # P1: 60 -> 41
    board.visit("S1", "S1", "S1")     # P3: 3
    board.visit("S10", "S1", "SB")    # P2: 36 -> 5
    board.visit("S1", "S1", "S1")     # P4: 3
    board.visit("S1", "S1", "S1")     # P1: 3 -> 2
    board.visit("S1", "S1", "S1")     # P3: 3
    board.visit("D1")                 # P2: Rest 2 -> 0, Checkout (Team A, Werfer P2)
    _persist(board)

    out = matches.get_match_stats(1)
    p1, p2, p3, p4 = out["players"]
    assert [len(s["players"]) for s in out["sides"]] == [2, 2]
    assert p1["three_dart_avg"] == 31.5  # 63 Punkte in 6 Darts
    assert p2["best_finish"] == 2 and p1["best_finish"] == 0
    assert p3["legs_won"] == 0 and p3["three_dart_avg"] == 3.0


def test_cricket_mpr(db, runner, board):
    _make_match(db, mode="cricket", x01_start_score=0)
    start_cricket(runner)
    board.visit("T20", "T20", "T20")  # Anna: 9 Marks (3 schließen, 6 Punkte-Marks)
    board.visit("S20", "S19", "S18")  # Ben: 3 Marks
    for target in ("T19", "T18", "T17", "T16", "T15"):
        board.visit(target, target, target)  # Anna schließt die Zahl
        board.visit("0", "0", "0")           # Ben wirft daneben
    board.visit("DB", "DB", "0")             # Anna schließt Bull -> Leg gewonnen
    _persist(board)

    anna, ben = matches.get_match_stats(1)["players"]
    assert anna["legs_won"] == 1
    assert anna["marks_per_round"] > ben["marks_per_round"] > 0
    assert anna["cricket_points"] > 0
    assert anna["three_dart_avg"] == 0.0  # kein x01


def test_unknown_match_is_404(db):
    with pytest.raises(HTTPException) as exc:
        matches.get_match_stats(99)
    assert exc.value.status_code == 404


def test_match_without_legs_returns_empty_stats(db):
    _make_match(db)
    out = matches.get_match_stats(1)
    assert out["legs"] == []
    assert all(p["three_dart_avg"] == 0.0 for p in out["players"])
