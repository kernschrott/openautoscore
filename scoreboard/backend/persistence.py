"""Writes completed legs/matches (as reported by MatchRunner's messages)
into the database and keeps each player's stats cache up to date.

Kept separate from game_logic.py on purpose: MatchRunner stays pure game
logic, testable without a database, and simply emits rich `leg_completed`
/ `match_completed` messages that this module knows how to persist.
"""
from __future__ import annotations

import datetime
import json

from sqlalchemy.orm import Session

from . import tournament_logic
from .db import session_scope
from .models import Leg, Match, MatchParticipant, PlayerStats, Visit


def persist_leg(msg: dict) -> None:
    match_id = msg.get("match_id")
    if match_id is None:
        return  # idle/demo mode - nothing to persist

    with session_scope() as session:
        leg = Leg(
            match_id=match_id,
            leg_number=msg["leg_number"],
            set_number=msg["set_number"],
            starting_side_index=msg["starting_side_index"],
            winner_side_index=msg["winner_side_index"],
            winner_id=msg["winner_player_id"],
            checkout_score=msg["checkout_score"],
            cricket_points=msg["cricket_points"],
            darts_used=msg["darts_used"],
        )
        session.add(leg)
        session.flush()

        for v in msg["visits"]:
            session.add(
                Visit(
                    leg_id=leg.id,
                    player_id=v["player_id"],
                    side_index=v["side_index"],
                    visit_number=v["visit_number"],
                    score_before=v["score_before"],
                    score_after=v["score_after"],
                    darts_thrown=v["darts_thrown"],
                    is_bust=v["is_bust"],
                    is_checkout=v["is_checkout"],
                    cricket_points_scored=v["cricket_points_scored"],
                    marks_scored=v["marks_scored"],
                    throws_json=json.dumps(v["throws"]),
                )
            )


def persist_match_completion(msg: dict) -> None:
    match_id = msg.get("match_id")
    if match_id is None:
        return

    with session_scope() as session:
        match = session.get(Match, match_id)
        if match is None:
            return
        match.winner_side_index = msg["winner_side_index"]
        match.winner_id = msg["winner_player_id"]
        match.status = "completed"
        match.completed_at = datetime.datetime.now(datetime.timezone.utc)
        session.flush()

        participant_ids = [
            p.player_id for p in session.query(MatchParticipant).filter_by(match_id=match_id).all()
        ]
        for player_id in participant_ids:
            _recompute_player_stats(session, player_id, match.mode)

        if match.tournament_match_id is not None:
            tournament_logic.handle_match_completed(session, match)


def _recompute_player_stats(session: Session, player_id: int, game_mode: str) -> None:
    participations = (
        session.query(MatchParticipant)
        .join(Match, MatchParticipant.match_id == Match.id)
        .filter(MatchParticipant.player_id == player_id, Match.status == "completed", Match.mode == game_mode)
        .all()
    )
    match_side = {p.match_id: p.side_index for p in participations}
    match_ids = list(match_side.keys())
    matches = session.query(Match).filter(Match.id.in_(match_ids)).all() if match_ids else []
    matches_played = len(matches)
    matches_won = sum(1 for m in matches if m.winner_side_index == match_side[m.id])
    matches_lost = matches_played - matches_won

    legs = session.query(Leg).filter(Leg.match_id.in_(match_ids)).all() if match_ids else []
    legs_played = len(legs)
    legs_won = sum(1 for l in legs if l.winner_side_index == match_side.get(l.match_id))
    best_finish = max((l.checkout_score for l in legs if l.winner_id == player_id and l.checkout_score), default=0)

    leg_ids = [l.id for l in legs]
    visits = (
        session.query(Visit).filter(Visit.leg_id.in_(leg_ids), Visit.player_id == player_id).all()
        if leg_ids
        else []
    )
    x01_visits = [v for v in visits if v.score_before is not None]
    total_points = sum(v.score_before - v.score_after for v in x01_visits)
    total_darts = sum(v.darts_thrown for v in x01_visits)
    three_dart_avg = round(total_points / total_darts * 3, 2) if total_darts else 0.0
    count_180 = sum(1 for v in x01_visits if (v.score_before - v.score_after) == 180)

    cricket_visits = [v for v in visits if v.marks_scored is not None]
    total_marks = sum(v.marks_scored for v in cricket_visits)
    marks_per_round = round(total_marks / len(cricket_visits), 2) if cricket_visits else 0.0

    stats = (
        session.query(PlayerStats)
        .filter_by(player_id=player_id, game_mode=game_mode, variant_key="overall")
        .one_or_none()
    )
    if stats is None:
        stats = PlayerStats(player_id=player_id, game_mode=game_mode, variant_key="overall")
        session.add(stats)

    stats.three_dart_avg = three_dart_avg
    stats.marks_per_round = marks_per_round
    stats.legs_played = legs_played
    stats.legs_won = legs_won
    stats.matches_played = matches_played
    stats.matches_won = matches_won
    stats.matches_lost = matches_lost
    stats.best_finish = best_finish
    stats.count_180 = count_180
