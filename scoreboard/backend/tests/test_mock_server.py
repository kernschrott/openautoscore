"""mock_server: Streuung der Wuerfe und die x01-Spielsimulation. Die Ereignisse
der Simulation laufen direkt durch den echten MatchRunner - so ist belegt, dass
die Regeln des Mocks (Double Out, Bust, Anwurf-Rotation) zum Backend passen."""
from __future__ import annotations

import math
import random

import pytest

import mock_server as mock
from backend.game_logic import MatchRunner

from .conftest import solo, start_x01


# --- Geometrie / Streuung -------------------------------------------------------


@pytest.mark.parametrize(
    "x, y, name, bed",
    [
        (0.0, 0.0, "DB", "DoubleBull"),
        (0.0, 0.07, "SB", "SingleBull"),
        (0.0, 0.605, "T20", "Triple"),
        (0.0, 0.98, "D20", "Double"),
        (0.0, 0.3, "S20", "SingleInner"),
        (0.0, 0.8, "S20", "SingleOuter"),
        (0.0, -0.605, "T3", "Triple"),  # y zeigt nach oben, die 3 liegt unten
        (0.605, 0.0, "T6", "Triple"),
        (0.0, 1.2, "M20", "Outside"),
    ],
)
def test_segment_at(x, y, name, bed):
    seg = mock.segment_at(x, y)
    assert (seg["name"], seg["bed"]) == (name, bed)


def test_throw_at_without_scatter_hits_the_target():
    for name, mult in [("T20", 3), ("D16", 2), ("S19", 1), ("DB", 2)]:
        seg = mock.throw_at(name, mult, 0.0)["segment"]
        assert (seg["name"], seg["multiplier"]) == (name, mult)


def test_throw_at_segment_matches_coords_and_clusters_around_target():
    rng = random.Random(1)
    throws = [mock.throw_at("T20", 3, 0.05, rng) for _ in range(500)]
    for t in throws:
        again = mock.segment_at(t["coords"]["x"], t["coords"]["y"])
        assert t["segment"] == again
    xs = [t["coords"]["x"] for t in throws]
    ys = [t["coords"]["y"] for t in throws]
    assert abs(sum(xs) / len(xs)) < 0.02
    assert abs(sum(ys) / len(ys) - mock.AIM_RADIUS[3]) < 0.02
    hits = sum(t["segment"]["name"] == "T20" for t in throws)
    assert 0.1 < hits / len(throws) < 0.6  # streut, trifft aber regelmaessig


def test_move_throw_shifts_in_mm_and_updates_segment():
    t = {"bouncer": False, "coords": {"x": 0.0, "y": 0.0}, "segment": mock.segment_at(0.0, 0.0)}
    moved = mock.move_throw(t, 0.0, 10.0)  # 10 mm nach oben: aus dem Bullseye ins Single Bull
    assert math.isclose(moved["coords"]["y"] * mock.BOARD_RADIUS_MM, 10.0)
    assert moved["segment"]["name"] == "SB"
    assert t["segment"]["name"] == "DB"  # Original bleibt unveraendert


def test_miss_lands_outside():
    seg = mock.throw_at("0", 0, 0.02, random.Random(2))["segment"]
    assert seg["multiplier"] == 0 and seg["name"].startswith("M")


# --- Zielwahl ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "score, darts, first",
    [(170, 3, ("T20", 3)), (40, 1, ("D20", 2)), (50, 1, ("DB", 2)), (100, 3, ("T20", 3)), (501, 3, ("T20", 3))],
)
def test_aim_for(score, darts, first):
    assert mock.aim_for(score, darts) == first


def test_finish_route_ends_on_a_double_and_sums_up():
    for score in range(2, 171):
        route = mock.finish_route(score, 3)
        if route is None:
            assert score in (169, 168, 166, 165, 163, 162, 159)  # Bogey-Zahlen
            continue
        assert sum(mock.dart_value(n, m) for n, m in route) == score
        assert route[-1][1] == 2


def test_setup_leaves_a_double():
    name, mult = mock.aim_for(59, 1)  # mit einem Dart nicht zu schliessen
    assert mult == 1 and 59 - int(name[1:]) in mock.DOUBLE_PREF


# --- komplette Spiele gegen den MatchRunner ---------------------------------------


def run_game(start: int, players: int, legs: int, seed: int, sigma: float = 0.07) -> list[dict]:
    runner = MatchRunner(start_score=start)
    names = [f"P{i + 1}" for i in range(players)]
    start_x01(runner, start=start, sides=solo(*names), legs=legs)
    messages: list[dict] = []
    for event, _pause, _note in mock.play_game(start, names, legs, sigma, random.Random(seed)):
        messages.extend(runner.handle_event(event))
    return messages


@pytest.mark.parametrize("start, players, legs", [(501, 3, 2), (301, 2, 1), (301, 1, 2), (501, 4, 1)])
def test_game_runs_to_a_valid_match_end(start, players, legs):
    messages = run_game(start, players, legs, seed=7)
    done = [m for m in messages if m["type"] == "match_completed"]
    assert len(done) == 1

    legs_done = [m for m in messages if m["type"] == "leg_completed"]
    wins = {}
    for leg in legs_done:
        wins[leg["winner_side_index"]] = wins.get(leg["winner_side_index"], 0) + 1
        assert leg["checkout_score"]  # jedes Leg endet mit einem Double-Out
        last = leg["visits"][-1]
        assert last["is_checkout"] and last["score_after"] == 0
        assert last["throws"][-1]["segment"]["multiplier"] == 2
    assert wins[done[0]["winner_side_index"]] == legs
    assert max(wins.values()) == legs and list(wins.values()).count(legs) == 1


def test_game_has_busts_and_short_visits_with_a_beginner():
    visits = []
    for seed in range(1, 6):
        messages = run_game(301, 2, 2, seed=seed, sigma=mock.SKILLS["anfaenger"])
        visits += [v for m in messages if m["type"] == "leg_completed" for v in m["visits"]]
    assert any(v["is_bust"] for v in visits)
    assert any(v["darts_thrown"] < 3 for v in visits)  # Bust/Checkout vor dem 3. Dart
    assert all(1 <= v["darts_thrown"] <= 3 for v in visits)


def test_game_leg_starter_rotates():
    messages = run_game(301, 2, 2, seed=11)
    starters = [m["starting_side_index"] for m in messages if m["type"] == "leg_completed"]
    assert starters[:2] == [0, 1]


def run_bull_out_game(players: int, seed: int, sigma: float) -> list[dict]:
    runner = MatchRunner(start_score=301)
    names = [f"P{i + 1}" for i in range(players)]
    runner.load_match(
        match_id=1, mode="x01", sides=solo(*names), start_score=301, legs_to_win=2, sets_to_win=1, bull_out=True
    )
    messages: list[dict] = []
    for event, _pause, _note in mock.play_game(301, names, 2, sigma, random.Random(seed), bull_out=True):
        messages.extend(runner.handle_event(event))
    return messages


@pytest.mark.parametrize("players", [2, 3])
def test_game_with_bull_out_matches_the_backend(players):
    # "pro" streut eng: Gleichstaende (unter 3 mm) und damit Nachwurf-Runden kommen vor
    for seed in range(8):
        messages = run_bull_out_game(players, seed, mock.SKILLS["pro"])
        order = next(m["order"] for m in messages if m["type"] == "bull_out_completed")
        assert len([m for m in messages if m["type"] == "match_completed"]) == 1
        starters = [m["starting_side_index"] for m in messages if m["type"] == "leg_completed"]
        assert starters[0] == order[0]  # Sieger des Ausbullens beginnt
        if len(starters) > 1:
            assert starters[1] == order[1]


def test_bull_out_ties_lead_to_another_round():
    rounds = []
    for seed in range(30):
        msgs = run_bull_out_game(2, seed, mock.SKILLS["pro"])
        rounds.append(sum(m["type"] == "bull_out_round" for m in msgs))
    assert max(rounds) > 1


def test_no_bull_out_with_four_players():
    events = list(mock.play_game(301, ["A", "B", "C", "D"], 1, 0.07, random.Random(3), bull_out=True))
    assert not any(note and note.startswith("Ausbullen") for _e, _p, note in events)


def test_play_game_events_follow_the_board_protocol():
    statuses = [e["data"]["status"] for e, _p, _n in mock.play_game(301, ["A", "B"], 1, 0.07, random.Random(5))]
    assert set(statuses) <= {"Throw", "Takeout", "Takeout in progress"}
    assert statuses[-1] == "Throw"  # jede Aufnahme endet mit dem Reset
    assert statuses.count("Takeout in progress") >= 1
