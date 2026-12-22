from backend.db import Base

from .conftest import start_x01


def remaining(runner, idx=0):
    return runner.snapshot()["sides"][idx]["remaining"]


# --- Double In -------------------------------------------------------------


def test_double_in_darts_before_opening_score_nothing(runner, board):
    start_x01(runner, x01_in="double")
    board.visit("T20", "S20", "S5")
    assert remaining(runner) == 501
    assert runner.snapshot()["sides"][0]["opened"] is False


def test_double_in_counts_from_the_opening_double(runner, board):
    start_x01(runner, x01_in="double")
    board.visit("S20", "D10", "T20")  # S20 zaehlt nicht, D10 oeffnet, T20 zaehlt
    assert remaining(runner) == 501 - 20 - 60
    assert runner.snapshot()["sides"][0]["opened"] is True


def test_double_in_stays_open_in_later_visits(runner, board):
    start_x01(runner, x01_in="double")
    board.visit("D20", "0", "0")
    board.visit("S1")  # Ben, nicht offen
    board.visit("S20", "S20", "S20")  # Anna zaehlt direkt
    assert remaining(runner) == 501 - 40 - 60


def test_double_in_must_reopen_each_leg(runner, board):
    start_x01(runner, start=40, legs=2, x01_in="double")
    board.visit("D20")  # Anna oeffnet und checkt aus (D20 zaehlt als In)
    assert runner.snapshot()["sides"][0]["legs_won"] == 1
    assert all(not s["opened"] for s in runner.snapshot()["sides"])


def test_master_in_accepts_triple(runner, board):
    start_x01(runner, x01_in="master")
    board.visit("S20", "T20", "0")
    assert remaining(runner) == 501 - 60


# --- Out ---------------------------------------------------------------------


def test_straight_out_single_checkout_wins(runner, board):
    start_x01(runner, start=20, x01_out="straight")
    board.visit("S20")
    assert len(board.of_type("match_completed")) == 1


def test_straight_out_allows_remaining_one(runner, board):
    start_x01(runner, start=21, x01_out="straight")
    board.visit("S20")
    assert remaining(runner) == 1
    assert not any(s["bust_pending"] for s in runner.snapshot()["sides"])


def test_double_out_remaining_one_is_bust(runner, board):
    start_x01(runner, start=21)
    board.wirf("S20")
    assert runner.snapshot()["sides"][0]["bust_pending"] is True


def test_master_out_triple_wins(runner, board):
    start_x01(runner, start=60, x01_out="master")
    board.visit("T20")
    assert len(board.of_type("match_completed")) == 1


def test_master_out_double_wins(runner, board):
    start_x01(runner, start=40, x01_out="master")
    board.visit("D20")
    assert len(board.of_type("match_completed")) == 1


def test_master_out_single_is_bust(runner, board):
    start_x01(runner, start=20, x01_out="master")
    board.wirf("S20")
    assert runner.snapshot()["sides"][0]["bust_pending"] is True


def test_dart_after_master_checkout_is_ignored(runner, board):
    start_x01(runner, start=60, x01_out="master")
    board.wirf("T20", "T20")
    snap = runner.snapshot()
    assert snap["provisional_winner"] is not None
    assert snap["current_throws"][1]["ignored"] is True


def test_snapshot_exposes_rules(runner):
    start_x01(runner, x01_in="double", x01_out="master")
    snap = runner.snapshot()
    assert (snap["x01_in"], snap["x01_out"]) == ("double", "master")


# --- Datenbank -----------------------------------------------------------------


def test_missing_columns_are_added_to_existing_db(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, text

    from backend import db, models  # noqa: F401

    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE matches (id INTEGER PRIMARY KEY, mode VARCHAR(20) NOT NULL)"))
        conn.execute(text("INSERT INTO matches (id, mode) VALUES (1, 'x01')"))
    monkeypatch.setattr(db, "engine", engine)
    Base.metadata.create_all(engine)
    db._add_missing_columns()
    with engine.connect() as conn:
        row = conn.execute(text("SELECT x01_in, x01_out FROM matches WHERE id = 1")).one()
    assert tuple(row) == ("straight", "double")


# --- Turniere ---------------------------------------------------------------------


def test_tournament_matches_inherit_in_out_rules(db_session, monkeypatch):
    from contextlib import contextmanager

    import pytest
    from fastapi import HTTPException

    from backend.models import Match, Player, TournamentMatch
    from backend.routers import tournaments

    @contextmanager
    def fake_scope():
        yield db_session

    monkeypatch.setattr(tournaments, "session_scope", fake_scope)
    players = [Player(name=f"P{i}") for i in range(3)]
    db_session.add_all(players)
    db_session.flush()
    ids = [p.id for p in players]

    with pytest.raises(HTTPException):
        tournaments.create_tournament(
            tournaments.TournamentIn(name="X", format="knockout", player_ids=ids, x01_in="bogus")
        )

    out = tournaments.create_tournament(
        tournaments.TournamentIn(name="T", format="knockout", player_ids=ids, x01_in="double", x01_out="master")
    )
    assert (out["x01_in"], out["x01_out"]) == ("double", "master")

    tm = db_session.query(TournamentMatch).filter_by(tournament_id=out["id"], status="ready").first()
    result = tournaments.create_tournament_match(out["id"], tm.id)
    match = db_session.get(Match, result["match_id"])
    assert (match.x01_in, match.x01_out) == ("double", "master")
