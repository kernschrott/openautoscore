"""Throw order: free-for-all round-robin, strict team alternation, and the
leg-opener rotating from leg to leg."""
from .conftest import solo, start_x01

TEAMS = [[(1, "A1"), (2, "A2")], [(3, "B1"), (4, "B2")]]


def on_turn(runner) -> str:
    snap = runner.snapshot()
    side = snap["sides"][snap["current_side_index"]]
    return side["participants"][snap["current_slot_index"]]["name"]


def test_free_for_all_round_robin(runner, board):
    start_x01(runner, sides=solo("P1", "P2", "P3"))
    order = []
    for _ in range(4):
        order.append(on_turn(runner))
        board.visit("S1")
    assert order == ["P1", "P2", "P3", "P1"]


def test_teams_alternate_every_throw(runner, board):
    start_x01(runner, sides=TEAMS)
    order = []
    for _ in range(5):
        order.append(on_turn(runner))
        board.visit("S1")
    assert order == ["A1", "B1", "A2", "B2", "A1"]


def test_team_shares_one_score(runner, board):
    start_x01(runner, sides=TEAMS)
    board.visit("T20")  # A1
    board.visit("S1")  # B1
    board.visit("T20")  # A2
    assert runner.snapshot()["sides"][0]["remaining"] == 381
    assert runner.snapshot()["team_mode"] is True


def test_team_stats_are_per_player(runner, board):
    start_x01(runner, sides=TEAMS)
    board.visit("T20", "T20", "T20")  # A1: 180
    board.visit("S1", "S1", "S1")  # B1
    board.visit("S20", "S20", "S20")  # A2: 60
    a1, a2 = runner.snapshot()["sides"][0]["participants"]
    assert a1["average"] == 180.0
    assert a1["count_180"] == 1
    assert a2["average"] == 60.0
    assert a2["count_180"] == 0


def test_team_side_name(runner):
    start_x01(runner, sides=TEAMS)
    assert runner.snapshot()["sides"][0]["name"] == "A1 & A2"


def test_leg_opener_rotates(runner, board):
    start_x01(runner, start=40, legs=3, sides=solo("P1", "P2", "P3"))
    assert on_turn(runner) == "P1"
    board.visit("D20")  # P1 wins leg 1
    assert on_turn(runner) == "P2"
    board.visit("D20")  # P2 wins leg 2
    assert on_turn(runner) == "P3"


def test_leg_opener_rotates_through_team_rotation(runner, board):
    start_x01(runner, start=40, legs=3, sides=TEAMS)
    board.visit("D20")  # A1 wins leg 1
    assert on_turn(runner) == "B1"
    board.visit("D20")  # B1 wins leg 2
    assert on_turn(runner) == "A2"


def test_leg_completed_reports_starting_side(runner, board):
    start_x01(runner, start=40, legs=2)
    board.visit("D20")  # leg 1, Anna started
    board.visit("D20")  # leg 2, Ben started and wins
    legs = board.of_type("leg_completed")
    assert [leg["starting_side_index"] for leg in legs] == [0, 1]
    assert [leg["winner_side_index"] for leg in legs] == [0, 1]
