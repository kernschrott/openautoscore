"""Correction window (correct_throw) and the manual commit fallback
(commit_takeout)."""
from .conftest import start_x01


def remaining(runner, idx=0):
    return runner.snapshot()["sides"][idx]["remaining"]


def test_correct_misread_dart(runner, board):
    start_x01(runner)
    board.wirf("S1")  # camera misread, was actually T20
    runner.correct_throw(0, "T20", 3)
    assert remaining(runner) == 441
    throws = runner.snapshot()["current_throws"]
    assert throws[0]["overridden"] is True
    assert throws[0]["segment"]["name"] == "T20"


def test_fill_in_undetected_dart(runner, board):
    start_x01(runner)
    board.wirf("T20", "T20")
    runner.correct_throw(2, "T20", 3)  # third dart never detected
    assert remaining(runner) == 321


def test_correction_still_possible_during_takeout(runner, board):
    start_x01(runner)
    board.wirf("S1", "S1", "S1")
    board.takeout()
    runner.correct_throw(1, "T20", 3)
    board.reset()
    assert remaining(runner) == 501 - 1 - 60 - 1


def test_correction_survives_later_camera_events(runner, board):
    start_x01(runner)
    board.wirf("S1")
    runner.correct_throw(0, "T20", 3)
    board.wirf("S20")  # the board re-sends the whole throw list incl. the misread S1
    assert remaining(runner) == 501 - 60 - 20


def test_correction_can_turn_bust_into_checkout(runner, board):
    start_x01(runner, start=40)
    board.wirf("S20", "S20")  # would be a bust (no double)
    assert runner.snapshot()["sides"][0]["bust_pending"] is True
    runner.correct_throw(1, "D10", 2)
    assert runner.snapshot()["sides"][0]["bust_pending"] is False
    assert runner.snapshot()["provisional_winner"]["name"] == "Anna"


def test_correction_can_retract_provisional_winner(runner, board):
    start_x01(runner, start=40)
    board.wirf("D20")
    assert runner.snapshot()["provisional_winner"] is not None
    runner.correct_throw(0, "S20", 1)
    assert runner.snapshot()["provisional_winner"] is None


def test_invalid_index_rejected(runner):
    start_x01(runner)
    assert runner.correct_throw(3, "T20", 3) is None
    assert runner.correct_throw(-1, "T20", 3) is None


def test_corrections_cleared_for_next_visit(runner, board):
    start_x01(runner)
    board.wirf("S1")
    runner.correct_throw(0, "T20", 3)
    board.takeout()
    board.reset()
    assert runner.snapshot()["current_throws"] == [None, None, None]


def test_manual_commit_without_board_events(runner, board):
    start_x01(runner)
    board.wirf("T20", "T20")
    runner.correct_throw(2, "T20", 3)
    messages = runner.commit_takeout()
    assert [m["type"] for m in messages] == ["visit_completed", "match_state"]
    assert remaining(runner) == 321
    assert runner.snapshot()["current_side_index"] == 1


def test_manual_commit_of_fully_manual_visit(runner):
    start_x01(runner, start=40)
    runner.correct_throw(0, "D20", 2)
    messages = runner.commit_takeout()
    assert "match_completed" in [m["type"] for m in messages]


def test_reset_without_takeout_does_not_commit(runner, board):
    """A stray reset event (numThrows=0) with no prior Takeout must not
    commit an empty visit or skip the player's turn."""
    start_x01(runner)
    board.reset()
    assert runner.snapshot()["current_side_index"] == 0
    assert board.of_type("visit_completed") == []


def test_takeout_after_early_bust_passes_turn(runner, board):
    """Bust with the 1st dart, player pulls straight away: the board skips
    'Takeout' and goes to 'Takeout in progress' - the reset must still
    commit the bust and hand over to the next player."""
    start_x01(runner, start=40)
    board.wirf("T20")
    board.takeout()
    board.reset()
    snap = runner.snapshot()
    assert snap["current_side_index"] == 1
    assert snap["sides"][0]["remaining"] == 40
    assert board.of_type("visit_completed")[0]["is_bust"] is True


def test_takeout_after_two_darts_passes_turn(runner, board):
    start_x01(runner)
    board.wirf("T20", "T20")
    board.takeout()
    board.reset()
    assert runner.snapshot()["current_side_index"] == 1
    assert runner.snapshot()["sides"][0]["remaining"] == 381


def test_takeout_with_filled_in_dart_passes_turn(runner, board):
    start_x01(runner)
    runner.correct_throw(0, "T20", 3)  # dart never detected, entered by hand
    board.takeout()
    board.reset()
    assert runner.snapshot()["current_side_index"] == 1


def test_stray_takeout_without_darts_keeps_turn(runner, board):
    start_x01(runner)
    board.takeout()
    board.reset()
    assert runner.snapshot()["current_side_index"] == 0
    assert board.of_type("visit_completed") == []


def test_non_state_events_ignored(runner):
    start_x01(runner)
    assert runner.handle_event({"type": "motion_state", "data": {"darts": 1}}) == []


def test_correction_keeps_tapped_board_point_for_display(runner, board):
    start_x01(runner)
    board.wirf("S1")
    runner.correct_throw(0, "T20", 3, {"x": 0.01, "y": 0.6})
    throw = runner.snapshot()["current_throws"][0]
    assert throw["coords"] == {"x": 0.01, "y": 0.6}
    assert throw["overridden"] is True
    assert remaining(runner) == 441  # gewertet wird nur name/multiplier
