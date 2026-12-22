from backend.game_logic import cricket_marks, cricket_target

from .conftest import solo, start_cricket


def side(runner, idx):
    return runner.snapshot()["sides"][idx]


def close_all_but(board, keep_open: str | None = None):
    """Close every cricket number for the side on turn, one visit per
    number, with the opponent(s) missing in between (S1 is outside the
    cricket board). Leaves `keep_open` untouched."""
    for name in ["T20", "T19", "T18", "T17", "T16", "T15"]:
        if name[1:] == keep_open:
            continue
        board.visit(name)
        board.visit("S1")
    if keep_open != "B":
        board.visit("DB", "SB")
        board.visit("S1")


def test_targets_and_marks():
    assert cricket_target({"name": "T20"}) == "20"
    assert cricket_target({"name": "S15"}) == "15"
    assert cricket_target({"name": "DB"}) == "B"
    assert cricket_target({"name": "S14"}) is None
    assert cricket_target({"name": "0"}) is None
    assert cricket_marks({"name": "T20"}) == 3
    assert cricket_marks({"name": "SB"}) == 1
    assert cricket_marks({"name": "DB"}) == 2


def test_marks_accumulate_until_closed(runner, board):
    start_cricket(runner)
    board.wirf("S20")
    assert side(runner, 0)["marks"]["20"] == 1
    board.wirf("D20")
    assert side(runner, 0)["marks"]["20"] == 3
    assert side(runner, 0)["points"] == 0


def test_overflow_scores_when_opponent_open(runner, board):
    start_cricket(runner)
    board.visit("T20", "T20")  # close + 3 extra marks = 60 points
    assert side(runner, 0)["marks"]["20"] == 3
    assert side(runner, 0)["points"] == 60


def test_overflow_within_same_dart(runner, board):
    start_cricket(runner)
    board.visit("S20", "T20")  # 1 mark + 3 marks: closes with 2, 1 extra = 20
    assert side(runner, 0)["points"] == 20


def test_no_points_when_all_opponents_closed(runner, board):
    start_cricket(runner)
    board.visit("T20")  # Anna closes 20
    board.visit("T20")  # Ben closes 20
    board.visit("T20")  # Anna: dead number
    assert side(runner, 0)["points"] == 0


def test_non_cricket_numbers_are_misses(runner, board):
    start_cricket(runner)
    board.visit("T14", "S5", "0")
    assert side(runner, 0)["marks"] == {t: 0 for t in ["20", "19", "18", "17", "16", "15", "B"]}
    assert board.of_type("visit_completed")[0]["visit_score"] == 0


def test_bull_scores_25(runner, board):
    start_cricket(runner)
    board.visit("DB", "SB", "DB")  # 3 marks close, 2 extra = 50
    assert side(runner, 0)["points"] == 50


def test_win_needs_all_closed_and_enough_points(runner, board):
    start_cricket(runner)
    close_all_but(board)
    [done] = board.of_type("match_completed")
    assert done["winner_side_index"] == 0


def test_all_closed_but_behind_on_points_does_not_win(runner, board):
    start_cricket(runner)
    board.visit("S1")  # Anna
    board.visit("T20", "T20")  # Ben: closes 20, scores 60
    close_all_but(board, keep_open="20")  # Anna closes the other six
    board.visit("T20")  # Anna closes 20 - all closed, but 0 < 60
    assert board.of_type("match_completed") == []
    assert all(m >= 3 for m in side(runner, 0)["marks"].values())


def test_marks_per_round(runner, board):
    start_cricket(runner)
    board.visit("T20", "T19", "S18")  # 7 marks
    board.visit("S1")
    board.visit("S17")  # 1 mark
    assert side(runner, 0)["participants"][0]["mpr"] == 4.0


def test_provisional_winner_on_closing_dart(runner, board):
    start_cricket(runner)
    close_all_but(board, keep_open="B")
    board.wirf("DB", "SB")
    assert runner.snapshot()["provisional_winner"]["side_index"] == 0


def test_three_sides_points_only_while_someone_open(runner, board):
    start_cricket(runner, sides=solo("A", "B", "C"))
    board.visit("T20")  # A closes 20
    board.visit("T20")  # B closes 20
    board.visit("S1")  # C
    board.visit("T20")  # A: C still open -> 60 points
    assert side(runner, 0)["points"] == 60


def test_cutthroat_points_go_to_opponent(runner, board):
    start_cricket(runner, cutthroat=True)
    board.visit("T20", "T20")  # Anna closes 20, 3 surplus marks -> Ben gets 60
    assert side(runner, 0)["points"] == 0
    assert side(runner, 1)["points"] == 60
    assert board.of_type("visit_completed")[0]["visit_score"] == 60


def test_cutthroat_live_preview_before_commit(runner, board):
    start_cricket(runner, cutthroat=True)
    board.wirf("T20", "S20")
    assert side(runner, 1)["points"] == 20


def test_cutthroat_only_opponents_with_number_open_get_points(runner, board):
    start_cricket(runner, cutthroat=True, sides=solo("A", "B", "C"))
    board.visit("T20")  # A closes 20
    board.visit("T20")  # B closes 20
    board.visit("S1")  # C
    board.visit("T20")  # A: only C still has 20 open
    assert [side(runner, i)["points"] for i in range(3)] == [0, 0, 60]


def test_cutthroat_no_points_when_all_closed(runner, board):
    start_cricket(runner, cutthroat=True)
    board.visit("T20")  # Anna closes 20
    board.visit("T20")  # Ben closes 20
    board.visit("T20")  # dead number
    assert [side(runner, i)["points"] for i in range(2)] == [0, 0]


def test_cutthroat_all_closed_but_more_points_does_not_win(runner, board):
    start_cricket(runner, cutthroat=True)
    board.visit("S1")  # Anna
    board.visit("T20", "T20")  # Ben closes 20, Anna gets 60
    board.visit("S1")  # Anna
    board.visit("T19", "T19")  # Ben closes 19, Anna gets 57 more
    close_all_but(board, keep_open="20")  # Anna closes all but 20 (19 again: dead)
    board.visit("T20")  # Anna closes everything, but 117 > 0 -> no win
    assert board.of_type("match_completed") == []
    assert side(runner, 0)["points"] == 117


def test_cutthroat_win_with_fewer_points(runner, board):
    start_cricket(runner, cutthroat=True)
    board.visit("T20", "T20")  # Anna closes 20, Ben gets 60
    board.visit("S1")  # Ben
    close_all_but(board, keep_open="20")  # Anna closes the rest with 0 points
    [done] = board.of_type("match_completed")
    assert done["winner_side_index"] == 0


def test_board_bull_spellings_are_marked(runner, board):
    start_cricket(runner)
    board.visit("S25", "D25", "0")  # board may report bulls as S25 / D25
    assert side(runner, 0)["marks"]["B"] == 3
    assert runner.snapshot()["current_throws"][0] is None  # visit committed


def test_board_bull_numeric_names_are_marked(runner, board):
    start_cricket(runner)
    board.visit("25", "50", "0")
    assert side(runner, 0)["marks"]["B"] == 3


def test_darts_after_deciding_dart_do_not_count(runner, board):
    start_cricket(runner)
    close_all_but(board, keep_open="B")
    board.wirf("DB", "SB", "T20")
    snap = runner.snapshot()
    assert snap["provisional_winner"]["side_index"] == 0
    assert snap["current_throws"][2]["ignored"] is True
    assert not any(s["bust_pending"] for s in snap["sides"])
