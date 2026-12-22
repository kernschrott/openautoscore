"""Bracket/league bookkeeping in tournament_logic, against an in-memory
database. A played match is simulated by creating the `Match` row (plus
its `Leg` rows for the leg difference) the way the live pipeline would,
then calling handle_match_completed."""
from itertools import combinations

import pytest

from backend import tournament_logic
from backend.models import Leg, Match, MatchParticipant, Player, Tournament, TournamentMatch


def make_tournament(session, fmt: str, n_players: int, playoff_size: int = 4) -> tuple[Tournament, list[int]]:
    players = [Player(name=f"P{i + 1}") for i in range(n_players)]
    session.add_all(players)
    session.flush()
    tournament = Tournament(name="Test", format=fmt, status="in_progress", playoff_size=playoff_size)
    session.add(tournament)
    session.flush()
    ids = [p.id for p in players]
    tournament_logic.create_tournament_matches(session, tournament, ids)
    session.flush()
    return tournament, ids


def matches(session, tournament, stage=None, status=None) -> list[TournamentMatch]:
    q = session.query(TournamentMatch).filter_by(tournament_id=tournament.id)
    if stage:
        q = q.filter_by(stage=stage)
    if status:
        q = q.filter_by(status=status)
    return q.order_by(TournamentMatch.round_number, TournamentMatch.slot).all()


def play(session, tm: TournamentMatch, winner_id: int, legs: tuple[int, int] = (1, 0)) -> None:
    """Simulate finishing the tournament match: `legs` = (winner legs, loser legs)."""
    loser_id = tm.player2_id if winner_id == tm.player1_id else tm.player1_id
    match = Match(mode="x01", status="completed", winner_id=winner_id, winner_side_index=0, tournament_match_id=tm.id)
    session.add(match)
    session.flush()
    session.add(MatchParticipant(match_id=match.id, player_id=winner_id, side_index=0))
    session.add(MatchParticipant(match_id=match.id, player_id=loser_id, side_index=1))
    for i in range(legs[0]):
        session.add(Leg(match_id=match.id, leg_number=i + 1, winner_side_index=0))
    for i in range(legs[1]):
        session.add(Leg(match_id=match.id, leg_number=legs[0] + i + 1, winner_side_index=1))
    tm.match_id = match.id
    session.flush()
    tournament_logic.handle_match_completed(session, match)
    session.flush()


# --- helpers ------------------------------------------------------------------


def test_seeding_order_keeps_top_seeds_apart():
    assert tournament_logic._seeding_order(2) == [1, 2]
    assert tournament_logic._seeding_order(4) == [1, 4, 2, 3]
    assert tournament_logic._seeding_order(8) == [1, 8, 4, 5, 2, 7, 3, 6]


@pytest.mark.parametrize("n", [3, 4, 5, 6, 7, 8])
def test_round_robin_every_pair_exactly_once(n):
    ids = list(range(1, n + 1))
    rounds = tournament_logic._round_robin_pairs(ids)
    pairs = [frozenset(p) for rnd in rounds for p in rnd]
    assert len(pairs) == len(set(pairs))
    assert set(pairs) == {frozenset(c) for c in combinations(ids, 2)}
    for rnd in rounds:  # nobody plays twice in the same round
        flat = [pid for pair in rnd for pid in pair]
        assert len(flat) == len(set(flat))


# --- knockout -----------------------------------------------------------------


def test_knockout_four_players_bracket_shape(db_session):
    t, ids = make_tournament(db_session, "knockout", 4)
    r1 = [m for m in matches(db_session, t) if m.round_number == 1]
    final = [m for m in matches(db_session, t) if m.round_number == 2]
    assert len(r1) == 2 and all(m.status == "ready" for m in r1)
    assert len(final) == 1 and final[0].status == "pending"
    assert {m.player1_id for m in r1} | {m.player2_id for m in r1} == set(ids)


@pytest.mark.parametrize("n,byes", [(3, 1), (5, 3), (6, 2), (7, 1)])
def test_knockout_byes_advance_automatically(db_session, n, byes):
    t, ids = make_tournament(db_session, "knockout", n)
    r1 = [m for m in matches(db_session, t) if m.round_number == 1]
    auto = [m for m in r1 if m.status == "completed"]
    assert len(auto) == byes
    r2 = [m for m in matches(db_session, t) if m.round_number == 2]
    advanced = {pid for m in r2 for pid in (m.player1_id, m.player2_id) if pid}
    assert advanced == {m.winner_id for m in auto}


def test_knockout_winner_advances_to_final(db_session):
    t, _ = make_tournament(db_session, "knockout", 4)
    semi1, semi2 = [m for m in matches(db_session, t) if m.round_number == 1]
    play(db_session, semi1, semi1.player1_id)
    final = matches(db_session, t)[-1]
    assert final.player1_id == semi1.player1_id
    assert final.status == "pending"
    play(db_session, semi2, semi2.player2_id)
    assert final.player2_id == semi2.player2_id
    assert final.status == "ready"


def test_knockout_final_completes_tournament(db_session):
    t, _ = make_tournament(db_session, "knockout", 4)
    for m in [m for m in matches(db_session, t) if m.round_number == 1]:
        play(db_session, m, m.player1_id)
    final = matches(db_session, t)[-1]
    play(db_session, final, final.player2_id)
    assert t.status == "completed"
    assert t.winner_id == final.player2_id
    assert t.completed_at is not None


def test_knockout_with_bye_plays_to_the_end(db_session):
    t, _ = make_tournament(db_session, "knockout", 3)
    while t.status != "completed":
        ready = matches(db_session, t, status="ready")
        assert ready, "tournament stuck without a playable match"
        play(db_session, ready[0], ready[0].player1_id)
    assert t.winner_id is not None


# --- league -------------------------------------------------------------------


def test_league_creates_all_pairings(db_session):
    t, _ = make_tournament(db_session, "league", 4)
    league = matches(db_session, t, stage="league")
    assert len(league) == 6
    assert all(m.status == "ready" for m in league)


def test_league_standings_by_wins_then_leg_diff(db_session):
    t, ids = make_tournament(db_session, "league", 3)
    p1, p2, p3 = ids
    for m in matches(db_session, t, stage="league"):
        pair = {m.player1_id, m.player2_id}
        if pair == {p1, p2}:
            play(db_session, m, p1, legs=(2, 1))
        elif pair == {p1, p3}:
            play(db_session, m, p3, legs=(2, 0))
        else:  # p2 vs p3
            play(db_session, m, p2, legs=(2, 0))
    # all 1 win each -> leg diff: p1 +1-2=-1, p2 -1+2=+1, p3 +2-2=0
    standings = tournament_logic.compute_standings(db_session, t.id)
    assert [r["player_id"] for r in standings] == [p2, p3, p1]
    assert all(r["played"] == 2 and r["wins"] == 1 for r in standings)


def test_league_starts_playoffs_after_last_match(db_session):
    t, ids = make_tournament(db_session, "league", 4, playoff_size=2)
    league = matches(db_session, t, stage="league")
    for m in league[:-1]:
        play(db_session, m, m.player1_id)
    assert matches(db_session, t, stage="playoff") == []
    play(db_session, league[-1], league[-1].player1_id)
    [final] = matches(db_session, t, stage="playoff")
    standings = tournament_logic.compute_standings(db_session, t.id)
    assert {final.player1_id, final.player2_id} == {standings[0]["player_id"], standings[1]["player_id"]}
    assert final.status == "ready"


def test_league_playoff_seeded_by_table(db_session):
    t, ids = make_tournament(db_session, "league", 4, playoff_size=4)
    # lower id always wins -> table P1, P2, P3, P4
    for m in matches(db_session, t, stage="league"):
        play(db_session, m, min(m.player1_id, m.player2_id))
    semis = matches(db_session, t, stage="playoff")[:2]
    assert {semis[0].player1_id, semis[0].player2_id} == {ids[0], ids[3]}  # 1 vs 4
    assert {semis[1].player1_id, semis[1].player2_id} == {ids[1], ids[2]}  # 2 vs 3


def test_league_playoff_final_completes_tournament(db_session):
    t, ids = make_tournament(db_session, "league", 3, playoff_size=2)
    for m in matches(db_session, t, stage="league"):
        play(db_session, m, min(m.player1_id, m.player2_id))
    [final] = matches(db_session, t, stage="playoff")
    play(db_session, final, final.player1_id)
    assert t.status == "completed"
    assert t.winner_id == ids[0]
