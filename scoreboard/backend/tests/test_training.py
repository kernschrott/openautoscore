"""Training: a match with a single side (one player)."""
from .conftest import solo, start_cricket, start_x01


def test_x01_training_checkout_wins_match(runner, board):
    start_x01(runner, start=170, sides=solo("Anna"))
    board.visit("T20", "T20", "DB")
    completed = board.of_type("match_completed")
    assert completed and completed[0]["winner_side_index"] == 0


def test_x01_training_same_player_throws_every_visit(runner, board):
    start_x01(runner, sides=solo("Anna"))
    board.visit("T20", "T20", "T20")
    board.visit("S20", "S20", "S20")
    snap = runner.snapshot()
    assert snap["current_side_index"] == 0
    assert snap["sides"][0]["remaining"] == 501 - 180 - 60


def test_cricket_training_closing_all_wins(runner, board):
    start_cricket(runner, sides=solo("Anna"))
    for names in (("T20", "T19", "T18"), ("T17", "T16", "T15"), ("DB", "SB", "S1")):
        board.visit(*names)
    assert board.of_type("match_completed")
    assert runner.snapshot()["sides"][0]["points"] == 0
