from backend.game_logic import segment_value

from .conftest import solo, start_x01


def side(runner, idx):
    return runner.snapshot()["sides"][idx]


# --- segment values -----------------------------------------------------------


def test_segment_values():
    assert segment_value({"name": "T20", "multiplier": 3}) == 60
    assert segment_value({"name": "D16", "multiplier": 2}) == 32
    assert segment_value({"name": "S5", "multiplier": 1}) == 5
    assert segment_value({"name": "SB", "multiplier": 1}) == 25
    assert segment_value({"name": "DB", "multiplier": 2}) == 50
    assert segment_value({"name": "0", "multiplier": 0}) == 0


# --- live score ---------------------------------------------------------------


def test_score_updates_after_every_single_dart(runner, board):
    start_x01(runner)
    board.wirf("T20")
    assert side(runner, 0)["remaining"] == 441
    board.wirf("T20")
    assert side(runner, 0)["remaining"] == 381
    board.wirf("T20")
    assert side(runner, 0)["remaining"] == 321


def test_takeout_does_not_commit_yet(runner, board):
    start_x01(runner)
    board.wirf("T20", "T20", "T20")
    board.takeout()
    # Still Anna's turn, visit not committed - correction window still open.
    snap = runner.snapshot()
    assert snap["current_side_index"] == 0
    assert snap["takeout_active"] is True
    assert board.of_type("visit_completed") == []


def test_reset_commits_and_passes_turn(runner, board):
    start_x01(runner)
    board.visit("T20", "T20", "T20")
    snap = runner.snapshot()
    assert snap["current_side_index"] == 1
    assert snap["sides"][0]["remaining"] == 321
    assert snap["current_throws"] == [None, None, None]
    [visit] = board.of_type("visit_completed")
    assert visit["visit_score"] == 180
    assert visit["darts_thrown"] == 3


def test_three_fixed_slots_even_before_any_dart(runner):
    start_x01(runner)
    assert runner.snapshot()["current_throws"] == [None, None, None]


# --- bust ---------------------------------------------------------------------


def test_bust_below_zero_resets_score(runner, board):
    start_x01(runner, start=40)
    board.wirf("T20")
    assert side(runner, 0)["bust_pending"] is True
    assert side(runner, 0)["remaining"] == 40  # live view shows old score on bust
    board.takeout()
    board.reset()
    assert side(runner, 0)["remaining"] == 40
    [visit] = board.of_type("visit_completed")
    assert visit["is_bust"] is True


def test_bust_on_remaining_one(runner, board):
    start_x01(runner, start=40)
    board.visit("S19", "S20")  # 40 - 39 = 1 -> bust
    assert side(runner, 0)["remaining"] == 40


def test_bust_when_finishing_without_double(runner, board):
    start_x01(runner, start=40)
    board.visit("S20", "S20")  # exactly 0, but last dart not a double
    assert side(runner, 0)["remaining"] == 40
    assert board.of_type("visit_completed")[0]["is_bust"] is True


# --- checkout -----------------------------------------------------------------


def test_checkout_with_double(runner, board):
    start_x01(runner, start=40, legs=2)
    board.visit("D20")
    assert side(runner, 0)["legs_won"] == 1
    [leg] = board.of_type("leg_completed")
    assert leg["winner_side_index"] == 0
    assert leg["checkout_score"] == 40
    assert leg["darts_used"] == 1


def test_checkout_with_bullseye(runner, board):
    start_x01(runner, start=50)
    board.visit("DB")
    assert board.of_type("match_completed")


def test_checkout_after_two_darts(runner, board):
    start_x01(runner, start=40)
    board.visit("S20", "D10")
    [visit] = board.of_type("visit_completed")
    assert visit["is_checkout"] is True
    assert visit["darts_thrown"] == 2


def test_dart_after_checkout_is_ignored(runner, board):
    """Checkout with the 1st dart, but the player throws on anyway: the
    extra darts must not turn the checkout into a bust."""
    start_x01(runner, start=40)
    board.wirf("D20", "T20", "S5")
    snap = runner.snapshot()
    assert snap["sides"][0]["bust_pending"] is False
    assert snap["provisional_winner"]["name"] == "Anna"
    assert [t["ignored"] for t in snap["current_throws"]] == [False, True, True]
    board.takeout()
    board.reset()
    [visit] = board.of_type("visit_completed")
    assert visit["is_checkout"] is True
    assert visit["is_bust"] is False
    assert visit["darts_thrown"] == 1
    assert board.of_type("match_completed")


def test_dart_after_checkout_ignored_in_leg_stats(runner, board):
    start_x01(runner, start=40, legs=2)
    board.visit("S20", "D10", "T20")
    [leg] = board.of_type("leg_completed")
    assert leg["checkout_score"] == 40
    assert leg["darts_used"] == 2
    assert runner.snapshot()["sides"][0]["legs_won"] == 1


def test_correcting_checkout_dart_counts_later_darts_again(runner, board):
    start_x01(runner, start=40)
    board.wirf("D20", "S1")
    runner.correct_throw(0, "S20", 1)  # was a misread - no checkout after all
    snap = runner.snapshot()
    assert [t["ignored"] for t in snap["current_throws"][:2]] == [False, False]
    assert snap["sides"][0]["remaining"] == 19


def test_provisional_winner_before_commit(runner, board):
    start_x01(runner, start=40)
    board.wirf("D20")
    winner = runner.snapshot()["provisional_winner"]
    assert winner == {"side_index": 0, "player_id": 1, "name": "Anna"}
    assert board.of_type("match_completed") == []


def test_no_provisional_winner_if_leg_does_not_decide_match(runner, board):
    start_x01(runner, start=40, legs=2)
    board.wirf("D20")
    assert runner.snapshot()["provisional_winner"] is None


# --- legs / sets / match ------------------------------------------------------


def test_new_leg_resets_scores_and_rotates_starter(runner, board):
    start_x01(runner, start=40, legs=2)
    board.visit("D20")  # Anna wins leg 1
    snap = runner.snapshot()
    assert snap["leg_number"] == 2
    assert [s["remaining"] for s in snap["sides"]] == [40, 40]
    assert snap["current_side_index"] == 1  # Ben opens leg 2
    assert board.of_type("leg_started")[0]["leg_number"] == 2


def test_match_ends_after_legs_to_win(runner, board):
    start_x01(runner, start=40, legs=2)
    board.visit("D20")  # leg 1: Anna
    board.visit("S1")  # leg 2: Ben opens, no finish
    board.visit("D20")  # Anna finishes leg 2
    [done] = board.of_type("match_completed")
    assert done["winner_side_index"] == 0
    assert done["winner_player_id"] == 1
    assert runner.match_active is False


def test_sets(runner, board):
    start_x01(runner, start=40, legs=1, sets=2)
    board.visit("D20")  # Anna wins set 1
    snap = runner.snapshot()
    assert snap["set_number"] == 2
    assert snap["sides"][0]["sets_won"] == 1
    assert snap["sides"][0]["legs_won"] == 0  # legs reset per set
    assert board.of_type("match_completed") == []


def test_leg_completed_contains_all_visits(runner, board):
    start_x01(runner, start=100)
    board.visit("T20")  # Anna 40
    board.visit("S1")  # Ben 99
    board.visit("D20")  # Anna checks out
    [leg] = board.of_type("leg_completed")
    assert [v["side_index"] for v in leg["visits"]] == [0, 1, 0]
    assert leg["darts_used"] == 2


# --- stats --------------------------------------------------------------------


def test_three_dart_average(runner, board):
    start_x01(runner)
    board.visit("T20", "T20", "T20")  # Anna 180
    board.visit("S1", "S1", "S1")  # Ben 3
    board.visit("S20", "S20", "S20")  # Anna 60
    assert side(runner, 0)["participants"][0]["average"] == 120.0
    assert side(runner, 1)["participants"][0]["average"] == 3.0


def test_leg_average_resets_each_leg_but_match_average_does_not(runner, board):
    start_x01(runner, start=100, legs=2)
    board.visit("T20", "T20")  # Anna 120 > 100: Bust (2 Darts, 0 Punkte)
    board.visit("S1", "S1", "S1")  # Ben 3
    board.visit("S20", "D20")  # Anna 60 -> 40
    board.visit("S1", "S1", "S1")  # Ben 3
    board.visit("D20")  # Anna gewinnt Leg 1
    anna = side(runner, 0)["participants"][0]
    # Neues Leg: Leg-Ø startet bei 0, Match-Ø bleibt: 100 Punkte in 5 Darts -> 60.0
    assert anna["leg_average"] == 0.0
    assert anna["average"] == 60.0
    board.visit("S1", "S1", "S1")  # Ben eröffnet Leg 2 (Anstoß rotiert)
    board.visit("S20", "S20", "S20")  # Anna 60 in Leg 2
    anna = side(runner, 0)["participants"][0]
    assert anna["leg_average"] == 60.0


def test_bust_counts_darts_but_no_points_in_average(runner, board):
    start_x01(runner, start=100)
    board.visit("T20")  # 40 left, 1 dart
    board.visit("S1")
    board.visit("T20")  # bust, 1 dart, 0 points
    assert side(runner, 0)["participants"][0]["average"] == 90.0  # 60 / 2 * 3


def test_count_180(runner, board):
    start_x01(runner)
    board.visit("T20", "T20", "T20")
    assert side(runner, 0)["participants"][0]["count_180"] == 1


# --- idle mode ----------------------------------------------------------------


def test_idle_mode_never_ends_match(runner, board):
    runner.configure(40)
    board.visit("D20")
    assert board.of_type("match_completed") == []
    assert runner.snapshot()["leg_number"] == 2


def test_four_players_free_for_all(runner, board):
    start_x01(runner, sides=solo("A", "B", "C", "D"))
    for _ in range(4):
        board.visit("S20", "S20", "S20")
    assert [s["remaining"] for s in runner.snapshot()["sides"]] == [441] * 4
    assert runner.snapshot()["current_side_index"] == 0


def test_board_events_ignored_after_match_completed(runner, board):
    start_x01(runner, start=40)
    board.visit("D20")  # Anna wins the match
    before = runner.snapshot()
    board.wirf("T20")
    board.takeout()
    board.reset()
    assert runner.snapshot() == before
    assert len(board.of_type("visit_completed")) == 1


def test_new_match_counts_again_after_finished(runner, board):
    start_x01(runner, start=40)
    board.visit("D20")
    start_x01(runner, start=40)
    board.visit("S1")
    assert len(board.of_type("visit_completed")) == 2


def test_abort_returns_to_idle_without_counting(runner, board):
    start_x01(runner, start=40)
    runner.abort_match()
    board.visit("D20")
    assert board.of_type("visit_completed") == []
    assert runner.snapshot()["match_active"] is False


def test_no_corrections_or_commit_after_match_completed(runner, board):
    start_x01(runner, start=40)
    board.visit("D20")
    assert runner.correct_throw(0, "S20", 1) is None
    assert runner.commit_takeout() == []
    assert not any(s["bust_pending"] for s in runner.snapshot()["sides"])


def state_event(status, running=True, event=""):
    return {"type": "state", "data": {"status": status, "running": running, "event": event, "connected": True, "numThrows": 0}}


def test_board_state_unknown_until_first_event(runner):
    assert runner.snapshot()["board_state"] is None


def test_board_state_follows_service_restart_even_when_idle(runner):
    messages = runner.handle_event(state_event("Stopping", running=False))
    assert runner.snapshot()["board_state"] == "stopping"
    assert messages[-1]["board_state"] == "stopping"
    runner.handle_event(state_event("Stopped", running=False))
    assert runner.snapshot()["board_state"] == "stopped"
    runner.handle_event(state_event("Starting"))
    assert runner.snapshot()["board_state"] == "starting"
    runner.handle_event(state_event("Throw", event="Started"))
    assert runner.snapshot()["board_state"] == "running"


def test_board_state_reset_on_disconnect(runner):
    runner.handle_event(state_event("Throw"))
    runner.set_connected(False)
    assert runner.snapshot()["board_state"] is None
