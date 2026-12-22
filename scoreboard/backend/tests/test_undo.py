"""Undo (#43): die letzte gewertete Aufnahme zuruecknehmen, korrigieren und neu werten."""
from __future__ import annotations

from backend.game_logic import MatchRunner

from .conftest import Board, solo


def start(runner: MatchRunner, mode: str = "x01", start_score: int = 501, legs: int = 1, names=("Anna", "Ben")):
    runner.load_match(
        match_id=1, mode=mode, sides=solo(*names), start_score=start_score, legs_to_win=legs, sets_to_win=1
    )


def test_undo_restores_previous_player_with_his_darts(runner: MatchRunner, board: Board):
    start(runner)
    board.visit("T20", "T20", "S20")  # Anna 501 -> 361
    snap = runner.snapshot()
    assert snap["current_side_index"] == 1
    assert snap["can_undo"] and snap["undo_player"] == "Anna"

    snap = runner.undo_last_visit()
    assert snap is not None
    assert snap["current_side_index"] == 0
    assert snap["undo_active"] and not snap["can_undo"]
    assert [t["segment"]["name"] for t in snap["current_throws"]] == ["T20", "T20", "S20"]
    assert snap["sides"][0]["remaining"] == 361  # Vorschau wie waehrend der Aufnahme
    assert runner.sides[0].remaining == 501  # gewertet ist nichts mehr
    assert runner.match_visits == []


def test_corrected_visit_is_recommitted(runner: MatchRunner, board: Board):
    start(runner)
    board.visit("T20", "T20", "S20")
    runner.undo_last_visit()
    runner.correct_throw(2, "T20", 3)  # war in Wahrheit die dritte T20
    messages = runner.commit_takeout()
    visit = next(m for m in messages if m["type"] == "visit_completed")
    assert visit["visit_score"] == 180 and visit["remaining"] == 321
    snap = runner.snapshot()
    assert snap["current_side_index"] == 1 and not snap["undo_active"]
    assert runner.sides[0].participants[0].count_180 == 1
    assert len(runner.match_visits) == 1


def test_board_events_are_ignored_while_correcting(runner: MatchRunner, board: Board):
    start(runner)
    board.visit("T20", "T20", "S20")
    runner.undo_last_visit()
    board.wirf("S1")  # Ben wirft schon, waehrend Annas Aufnahme korrigiert wird
    board.reset()  # auch ein Reset wertet nichts
    snap = runner.snapshot()
    assert snap["undo_active"] and snap["current_side_index"] == 0
    assert [t["segment"]["name"] for t in snap["current_throws"]] == ["T20", "T20", "S20"]
    runner.commit_takeout()
    board.wirf("S1", "S5")  # danach kommen Bens Darts ganz normal an
    assert runner.snapshot()["sides"][1]["remaining"] == 495


def test_darts_thrown_during_correction_count_after_confirming(runner: MatchRunner, board: Board):
    start(runner)
    board.visit("T20", "T20", "S20")
    runner.undo_last_visit()
    board.wirf("S1")  # Ben wirft, waehrend Annas Aufnahme noch korrigiert wird
    runner.commit_takeout()
    snap = runner.snapshot()
    assert snap["current_side_index"] == 1
    assert [t and t["segment"]["name"] for t in snap["current_throws"]] == ["S1", None, None]
    assert snap["sides"][1]["remaining"] == 500


def test_only_one_step_back(runner: MatchRunner, board: Board):
    start(runner, names=("Anna", "Ben", "Cem"))
    board.visit("S1")
    board.visit("S2")
    runner.undo_last_visit()
    assert runner.snapshot()["current_side_index"] == 1
    assert runner.undo_last_visit() is None  # Anna laesst sich nicht auch noch zuruecknehmen
    runner.commit_takeout()
    assert runner.snapshot()["can_undo"]  # die neu gewertete Aufnahme schon


def test_no_undo_while_darts_are_in_the_current_visit(runner: MatchRunner, board: Board):
    start(runner)
    board.visit("S1")
    board.wirf("S20")
    assert not runner.snapshot()["can_undo"]
    assert runner.undo_last_visit() is None


def test_undo_of_a_bust(runner: MatchRunner, board: Board):
    start(runner, start_score=40)
    board.visit("T20")  # Bust, bleibt 40
    runner.undo_last_visit()
    runner.correct_throw(0, "D20", 2)
    messages = runner.commit_takeout()
    assert any(m["type"] == "match_completed" for m in messages)


def test_no_undo_across_a_finished_leg(runner: MatchRunner, board: Board):
    start(runner, start_score=40, legs=2)
    board.visit("D20")  # Anna gewinnt Leg 1, das ist gespeichert
    snap = runner.snapshot()
    assert snap["leg_number"] == 2 and not snap["can_undo"]
    assert runner.undo_last_visit() is None


def test_undo_restores_cricket_points_of_all_sides(runner: MatchRunner, board: Board):
    start(runner, mode="cricket")
    board.visit("T20", "T20")  # Anna: 20 zu, 60 Punkte
    assert runner.sides[0].points == 60
    runner.undo_last_visit()
    assert runner.sides[0].points == 0 and runner.sides[0].marks["20"] == 0
    runner.commit_takeout()
    assert runner.sides[0].points == 60 and runner.sides[0].marks["20"] == 3
