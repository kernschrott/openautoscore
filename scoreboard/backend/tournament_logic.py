"""Bracket/league generation and progression for tournaments.

A tournament is x01-only, solo-players-only, uniform race length (see
models.Tournament). Every played tournament match is a plain `Match` row
(mode="x01", 2 solo sides) tagged via `Match.tournament_match_id` - this
module only ever manipulates the `TournamentMatch` bookkeeping layer, never
the game engine itself, so it's independently testable without a running
MatchRunner.

Two formats, sharing the same bracket machinery:
- "knockout": participants go straight into a single-elimination bracket
  (`stage="bracket"`), seeded by a random draw.
- "league": participants all play each other once (`stage="league"`, via
  the classic round-robin "circle method"); once every league match is
  completed, the top `playoff_size` standings feed into a single-elimination
  bracket (`stage="playoff"`), seeded by league rank instead of a random draw.
"""
from __future__ import annotations

import random

from sqlalchemy.orm import Session

from .models import Match, Tournament, TournamentMatch, TournamentParticipant


def _next_pow2(n: int) -> int:
    size = 1
    while size < n:
        size *= 2
    return size


def _seeding_order(size: int) -> list[int]:
    """Standard single-elimination seeding permutation for a bracket of
    `size` (power of 2) slots, e.g. size=8 -> [1,8,4,5,2,7,3,6] so seed 1
    and seed 2 can only meet in the final. Seed numbers beyond the real
    participant count are byes."""
    if size == 1:
        return [1]
    prev = _seeding_order(size // 2)
    order: list[int] = []
    for s in prev:
        order.append(s)
        order.append(size + 1 - s)
    return order


def _build_bracket(session: Session, tournament: Tournament, stage: str, ranked_player_ids: list[int]) -> None:
    """Creates every TournamentMatch row for a single-elimination bracket
    over `ranked_player_ids` (index 0 = seed 1, best seed), including empty
    future rounds, and immediately resolves any byes by propagating them
    forward. `ranked_player_ids` should already be in the desired seed
    order - random-shuffled for a fresh knockout draw, or league-standings
    order for a league's playoff stage."""
    n = len(ranked_player_ids)
    size = _next_pow2(n)
    order = _seeding_order(size)
    seed_to_player = {i + 1: pid for i, pid in enumerate(ranked_player_ids)}

    total_rounds = size.bit_length() - 1  # size=8 -> 3 rounds
    matches_by_round: dict[int, list[TournamentMatch]] = {}

    round1: list[TournamentMatch] = []
    for slot in range(size // 2):
        seed_a = order[slot * 2]
        seed_b = order[slot * 2 + 1]
        p1 = seed_to_player.get(seed_a)
        p2 = seed_to_player.get(seed_b)
        tm = TournamentMatch(
            tournament_id=tournament.id,
            stage=stage,
            round_number=1,
            slot=slot,
            player1_id=p1,
            player2_id=p2,
            status="ready" if p1 and p2 else "pending",
        )
        session.add(tm)
        round1.append(tm)
    matches_by_round[1] = round1

    for r in range(2, total_rounds + 1):
        count = size // (2**r)
        round_matches = [
            TournamentMatch(tournament_id=tournament.id, stage=stage, round_number=r, slot=slot, status="pending")
            for slot in range(count)
        ]
        for tm in round_matches:
            session.add(tm)
        matches_by_round[r] = round_matches

    session.flush()

    # Resolve byes (a round-1 match with only one real player) immediately,
    # cascading forward in case that creates further byes (only possible
    # with more byes than real rounds, i.e. tiny/odd participant counts).
    for tm in round1:
        if tm.player1_id and not tm.player2_id or tm.player2_id and not tm.player1_id:
            winner = tm.player1_id or tm.player2_id
            tm.winner_id = winner
            tm.status = "completed"
            _advance_winner(session, tournament, tm, matches_by_round)


def _advance_winner(
    session: Session,
    tournament: Tournament,
    completed: TournamentMatch,
    matches_by_round: dict[int, list[TournamentMatch]] | None = None,
) -> None:
    """Feeds a completed bracket/playoff match's winner into the next
    round, or finishes the tournament if it was the final."""
    round_matches = None
    if matches_by_round is not None:
        round_matches = matches_by_round.get(completed.round_number + 1)
    if round_matches is None:
        round_matches = (
            session.query(TournamentMatch)
            .filter_by(tournament_id=completed.tournament_id, stage=completed.stage, round_number=completed.round_number + 1)
            .all()
        )

    if not round_matches:
        # Completed match was the final of this stage.
        tournament.winner_id = completed.winner_id
        tournament.status = "completed"
        import datetime

        tournament.completed_at = datetime.datetime.now(datetime.timezone.utc)
        return

    next_match = next(m for m in round_matches if m.slot == completed.slot // 2)
    if completed.slot % 2 == 0:
        next_match.player1_id = completed.winner_id
    else:
        next_match.player2_id = completed.winner_id

    if next_match.player1_id and next_match.player2_id:
        next_match.status = "ready"


def _round_robin_pairs(player_ids: list[int]) -> list[list[tuple[int, int]]]:
    """Classic circle-method round-robin: returns a list of rounds, each a
    list of (player_a, player_b) pairs, covering every combination exactly
    once. Odd participant counts get a bye slot (simply omitted, that
    player sits out that round) via a `None` placeholder."""
    ids: list[int | None] = list(player_ids)
    if len(ids) % 2 == 1:
        ids.append(None)
    n = len(ids)
    rounds: list[list[tuple[int, int]]] = []
    for _ in range(n - 1):
        pairs: list[tuple[int, int]] = []
        for i in range(n // 2):
            a, b = ids[i], ids[n - 1 - i]
            if a is not None and b is not None:
                pairs.append((a, b))
        rounds.append(pairs)
        ids = [ids[0]] + [ids[-1]] + ids[1:-1]
    return rounds


def create_tournament_matches(session: Session, tournament: Tournament, player_ids: list[int]) -> None:
    """Entry point called right after a Tournament + its
    TournamentParticipant rows are created: generates every TournamentMatch
    row for the chosen format."""
    if tournament.format == "knockout":
        shuffled = list(player_ids)
        random.shuffle(shuffled)
        _build_bracket(session, tournament, "bracket", shuffled)
    else:
        rounds = _round_robin_pairs(player_ids)
        for round_number, pairs in enumerate(rounds, start=1):
            for slot, (p1, p2) in enumerate(pairs):
                session.add(
                    TournamentMatch(
                        tournament_id=tournament.id,
                        stage="league",
                        round_number=round_number,
                        slot=slot,
                        player1_id=p1,
                        player2_id=p2,
                        status="ready",
                    )
                )


def compute_standings(session: Session, tournament_id: int) -> list[dict]:
    """League table sorted by wins desc, then leg-difference desc. Only
    considers completed `stage="league"` matches - a match's leg score is
    read from the underlying Match's participant Leg rows."""
    from .models import Leg, MatchParticipant

    league_matches = (
        session.query(TournamentMatch)
        .filter_by(tournament_id=tournament_id, stage="league", status="completed")
        .all()
    )
    stats: dict[int, dict] = {}

    def bump(pid: int) -> dict:
        return stats.setdefault(pid, {"player_id": pid, "played": 0, "wins": 0, "losses": 0, "legs_for": 0, "legs_against": 0})

    for tm in league_matches:
        a, b = tm.player1_id, tm.player2_id
        bump(a)
        bump(b)
        stats[a]["played"] += 1
        stats[b]["played"] += 1
        if tm.winner_id == a:
            stats[a]["wins"] += 1
            stats[b]["losses"] += 1
        else:
            stats[b]["wins"] += 1
            stats[a]["losses"] += 1

        if tm.match_id is not None:
            side_by_player = {
                mp.player_id: mp.side_index
                for mp in session.query(MatchParticipant).filter_by(match_id=tm.match_id).all()
            }
            legs_won = {a: 0, b: 0}
            for leg in session.query(Leg).filter_by(match_id=tm.match_id).all():
                for pid in (a, b):
                    if leg.winner_side_index == side_by_player.get(pid):
                        legs_won[pid] += 1
            stats[a]["legs_for"] += legs_won[a]
            stats[a]["legs_against"] += legs_won[b]
            stats[b]["legs_for"] += legs_won[b]
            stats[b]["legs_against"] += legs_won[a]

    rows = list(stats.values())
    for row in rows:
        row["legs_diff"] = row["legs_for"] - row["legs_against"]
    rows.sort(key=lambda r: (-r["wins"], -r["legs_diff"]))
    return rows


def maybe_start_playoffs(session: Session, tournament: Tournament) -> None:
    """Once every league-stage match is completed, seed the playoff bracket
    from the standings (top `playoff_size`). No-op if matches are still
    pending, playoffs already exist, or fewer than 2 players qualify."""
    if tournament.format != "league":
        return
    pending = (
        session.query(TournamentMatch)
        .filter_by(tournament_id=tournament.id, stage="league")
        .filter(TournamentMatch.status != "completed")
        .count()
    )
    if pending > 0:
        return
    already_has_playoffs = (
        session.query(TournamentMatch).filter_by(tournament_id=tournament.id, stage="playoff").count()
    )
    if already_has_playoffs:
        return

    standings = compute_standings(session, tournament.id)
    qualifiers = [row["player_id"] for row in standings[: tournament.playoff_size]]
    if len(qualifiers) < 2:
        tournament.status = "completed"
        tournament.winner_id = qualifiers[0] if qualifiers else None
        return
    _build_bracket(session, tournament, "playoff", qualifiers)


def handle_match_completed(session: Session, match: Match) -> None:
    """Called from persistence.persist_match_completion for every completed
    Match that is tagged with a tournament_match_id."""
    tm = session.get(TournamentMatch, match.tournament_match_id)
    if tm is None:
        return
    tm.winner_id = match.winner_id
    tm.status = "completed"
    session.flush()

    tournament = session.get(Tournament, tm.tournament_id)
    if tournament is None:
        return

    if tm.stage in ("bracket", "playoff"):
        _advance_winner(session, tournament, tm)
    elif tm.stage == "league":
        maybe_start_playoffs(session, tournament)
