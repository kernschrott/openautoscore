"""Ausbullen vor dem ersten Leg: Reihenfolge nach Abstand zur Mitte, Gleichstand
wirft neu, Teams mit zufaelligem Werfer, kein Ausbullen im Training."""
import math

from backend.game_logic import BOARD_RADIUS_MM, rank_bull_out

from .conftest import segment, solo, start_x01

TEAMS = [[(1, "A1"), (2, "A2")], [(3, "B1"), (4, "B2")]]


def bull(name: str, mm: float | None = None) -> dict:
    """Dart mit Abstand `mm` zur Mitte (auf der x-Achse), ohne mm ohne coords."""
    t = {"segment": segment(name)}
    if mm is not None:
        t["coords"] = {"x": mm / BOARD_RADIUS_MM, "y": 0.0}
    return t


class BullBoard:
    """Wie conftest.Board, aber mit Koordinaten je Dart."""

    def __init__(self, runner):
        self.runner = runner
        self.throws: list[dict] = []
        self.messages: list[dict] = []

    def _send(self, status: str) -> None:
        event = {"type": "state", "data": {"status": status, "numThrows": len(self.throws), "throws": list(self.throws)}}
        self.messages.extend(self.runner.handle_event(event))

    def wirf(self, *darts: dict) -> None:
        for d in darts:
            self.throws.append(d)
            self._send("Takeout" if len(self.throws) == 3 else "Throw")

    def visit(self, *darts: dict) -> None:
        self.wirf(*darts)
        self._send("Takeout in progress")
        self.throws = []
        self._send("Throw")

    def of_type(self, t: str) -> list[dict]:
        return [m for m in self.messages if m["type"] == t]


def on_turn(runner) -> str:
    snap = runner.snapshot()
    return snap["sides"][snap["current_side_index"]]["participants"][snap["current_slot_index"]]["name"]


def test_without_bull_out_order_unchanged(runner):
    start_x01(runner)
    snap = runner.snapshot()
    assert snap["bull_out"] is None
    assert snap["side_order"] == [0, 1]


def test_training_never_bulls_out(runner):
    runner.load_match(1, "x01", solo("Anna"), 501, 1, 1, bull_out=True)
    assert runner.snapshot()["bull_out"] is None


def test_closer_dart_starts(runner):
    runner.load_match(1, "x01", solo("Anna", "Ben"), 501, 1, 1, bull_out=True)
    b = BullBoard(runner)
    assert on_turn(runner) == "Anna"
    b.wirf(bull("SB", 12.0))
    assert on_turn(runner) == "Ben"
    b.visit(bull("DB", 3.0))
    snap = runner.snapshot()
    assert snap["bull_out"] is None
    assert snap["side_order"] == [1, 0]
    assert on_turn(runner) == "Ben"
    assert snap["sides"][0]["remaining"] == 501  # Ausbull-Darts zaehlen nicht
    assert b.of_type("bull_out_completed")[0]["order"] == [1, 0]
    assert not b.of_type("visit_completed")


def test_tie_repeats_bull_out(runner):
    runner.load_match(1, "x01", solo("Anna", "Ben"), 501, 1, 1, bull_out=True)
    b = BullBoard(runner)
    b.visit(bull("SB", 10.0), bull("SB", 11.5))  # 1,5 mm: zu nah
    snap = runner.snapshot()
    assert snap["bull_out"]["round"] == 2
    assert "Gleichstand" in snap["bull_out"]["notice"]
    assert on_turn(runner) == "Anna"
    b.visit(bull("SB", 14.0), bull("SB", 8.0))
    assert runner.snapshot()["side_order"] == [1, 0]


def test_full_order_and_only_tied_rethrow(runner):
    """x01 mit 3 Spielern: komplette Reihenfolge, nur der Gleichstand wirft neu."""
    runner.load_match(1, "x01", solo("P1", "P2", "P3"), 501, 1, 1, bull_out=True)
    b = BullBoard(runner)
    b.visit(bull("SB", 10.0), bull("S20", 60.0), bull("SB", 11.0))
    snap = runner.snapshot()
    # P1/P3 Gleichstand vorne, P2 hinten
    assert [g["side_indices"] for g in snap["bull_out"]["groups"]] == [[0, 2], [1]]
    assert [t["name"] for t in snap["bull_out"]["throwers"]] == ["P1", "P3"]
    assert on_turn(runner) == "P1"
    b.visit(bull("SB", 15.0), bull("DB", 4.0))
    assert runner.snapshot()["side_order"] == [2, 0, 1]
    assert on_turn(runner) == "P3"


def test_four_sides_no_camera_bull_out(runner):
    """Bei 4 Seiten legt das Frontend die Reihenfolge fest: kein Ausbullen per Kamera."""
    runner.load_match(1, "x01", solo("P1", "P2", "P3", "P4"), 501, 1, 1, bull_out=True)
    snap = runner.snapshot()
    assert snap["bull_out"] is None
    assert snap["side_order"] == [0, 1, 2, 3]


def test_extra_darts_ignored(runner):
    runner.load_match(1, "x01", solo("Anna", "Ben"), 501, 1, 1, bull_out=True)
    b = BullBoard(runner)
    b.wirf(bull("SB", 12.0), bull("DB", 3.0), bull("T20", 90.0))
    throws = runner.snapshot()["current_throws"]
    assert [t["ignored"] for t in throws] == [False, False, True]
    b.visit()
    assert runner.snapshot()["side_order"] == [1, 0]


def test_rings_decide_without_coords(runner):
    runner.load_match(1, "x01", solo("Anna", "Ben"), 501, 1, 1, bull_out=True)
    b = BullBoard(runner)
    b.visit(bull("SB"), bull("DB"))
    assert runner.snapshot()["side_order"] == [1, 0]


def test_same_ring_without_coords_is_tie():
    assert rank_bull_out([(0, bull("SB")), (1, bull("SB", 5.0)), (2, bull("DB", 1.0))]) == [[2], [0, 1]]


def test_tie_chain_and_misses():
    groups = rank_bull_out([(0, bull("0")), (1, bull("S5", 80.0)), (2, bull("S5", 82.0)), (3, bull("0"))])
    assert groups == [[1, 2], [0, 3]]


def test_correction_with_coords(runner):
    runner.load_match(1, "x01", solo("Anna", "Ben"), 501, 1, 1, bull_out=True)
    b = BullBoard(runner)
    b.wirf(bull("SB", 12.0), bull("SB", 13.0))
    runner.correct_throw(0, "DB", 2, {"x": 0.0, "y": 2.0 / BOARD_RADIUS_MM})
    assert runner.snapshot()["bull_out"]["throwers"][0]["distance_mm"] == 2.0
    b.visit()
    assert runner.snapshot()["side_order"] == [0, 1]


def test_manual_commit_without_darts_changes_nothing(runner):
    runner.load_match(1, "x01", solo("Anna", "Ben"), 501, 1, 1, bull_out=True)
    runner.commit_takeout()
    snap = runner.snapshot()
    assert snap["bull_out"]["round"] == 1
    assert on_turn(runner) == "Anna"


def test_team_random_thrower_starts_for_team(runner):
    runner._rng.seed(1)
    runner.load_match(1, "x01", TEAMS, 501, 1, 1, bull_out=True)
    b = BullBoard(runner)
    bo = runner.snapshot()["bull_out"]
    a_name, b_name = (t["player_name"] for t in bo["throwers"])
    assert a_name in ("A1", "A2") and b_name in ("B1", "B2")
    assert on_turn(runner) == a_name
    b.visit(bull("SB", 12.0), bull("DB", 3.0))
    order = []
    for _ in range(4):
        order.append(on_turn(runner))
        b.visit(bull("S1", 100.0), bull("S1", 100.0), bull("S1", 100.0))
    assert order[0] == b_name and order[1] == a_name
    assert sorted(order) == ["A1", "A2", "B1", "B2"]


def test_leg_opener_rotates_from_bull_out_order(runner):
    runner.load_match(1, "x01", solo("Anna", "Ben"), 40, 3, 1, bull_out=True)
    b = BullBoard(runner)
    b.visit(bull("SB", 12.0), bull("DB", 3.0))
    assert on_turn(runner) == "Ben"
    b.visit({"segment": segment("D20")})  # Ben gewinnt Leg 1
    assert on_turn(runner) == "Anna"
    legs = b.of_type("leg_completed")
    assert legs[0]["starting_side_index"] == 1


def test_cricket_bull_out(runner):
    runner.load_match(1, "cricket", solo("Anna", "Ben", "Cem"), 0, 1, 1, bull_out=True)
    b = BullBoard(runner)
    b.visit(bull("SB", 9.0), bull("S20", 120.0), bull("DB", 1.0))
    assert runner.snapshot()["side_order"] == [2, 0, 1]
    assert on_turn(runner) == "Cem"
    assert runner.snapshot()["sides"][2]["marks"]["B"] == 0


def test_distance_uses_both_axes():
    t = {"segment": segment("SB"), "coords": {"x": 3 / BOARD_RADIUS_MM, "y": 4 / BOARD_RADIUS_MM}}
    from backend.game_logic import bull_distance_mm

    assert math.isclose(bull_distance_mm(t), 5.0)

