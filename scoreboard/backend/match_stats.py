"""Statistik eines einzelnen (beendeten) Matches, aus den persistierten
Leg-/Visit-Zeilen gebaut. Die Formeln entsprechen denen in
`persistence._recompute_player_stats` (3-Dart-Average, 180er, MPR), nur auf ein
Match und einen Werfer eingegrenzt - bei Teams zählt jeder Spieler für sich.
"""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from .models import Leg, Match, MatchParticipant, Player, Visit


def _visit_score(v: Visit) -> int:
    """Punkte der Aufnahme (x01). Ein Bust lässt den Score stehen -> 0."""
    if v.score_before is None or v.score_after is None:
        return 0
    return v.score_before - v.score_after


def _avg(points: int, darts: int) -> float:
    return round(points / darts * 3, 2) if darts else 0.0


def _player_stats(visits: list[Visit], legs_by_id: dict[int, Leg], player_id: int) -> dict:
    x01 = [v for v in visits if v.score_before is not None]
    cricket = [v for v in visits if v.marks_scored is not None]

    points = sum(_visit_score(v) for v in x01)
    darts = sum(v.darts_thrown for v in x01)

    # First 9: die ersten 3 Aufnahmen des Spielers je Leg.
    first9_points = first9_darts = 0
    by_leg: dict[int, list[Visit]] = {}
    for v in x01:
        by_leg.setdefault(v.leg_id, []).append(v)
    for leg_visits in by_leg.values():
        for v in sorted(leg_visits, key=lambda x: x.visit_number)[:3]:
            first9_points += _visit_score(v)
            first9_darts += v.darts_thrown

    scores = [(v, _visit_score(v)) for v in x01]
    won_legs = [l for l in legs_by_id.values() if l.winner_id == player_id]
    won_x01 = [l for l in won_legs if l.checkout_score]

    return {
        "darts": sum(v.darts_thrown for v in visits),
        "visits": len(visits),
        "three_dart_avg": _avg(points, darts),
        "first9_avg": _avg(first9_points, first9_darts),
        "count_100": sum(1 for v, s in scores if 100 <= s < 140),
        "count_140": sum(1 for v, s in scores if 140 <= s < 180),
        "count_180": sum(1 for v, s in scores if s == 180 and v.darts_thrown == 3),
        "busts": sum(1 for v in x01 if v.is_bust),
        "best_finish": max((l.checkout_score for l in won_x01), default=0),
        "best_leg_darts": min((l.darts_used for l in won_legs if l.darts_used), default=0),
        "legs_won": len(won_legs),
        "marks_per_round": round(sum(v.marks_scored for v in cricket) / len(cricket), 2) if cricket else 0.0,
        "marks": sum(v.marks_scored for v in cricket),
        "cricket_points": sum(v.cricket_points_scored or 0 for v in cricket),
    }


def _visit_out(v: Visit) -> dict:
    return {
        "player_id": v.player_id,
        "side_index": v.side_index,
        "visit_number": v.visit_number,
        "score_before": v.score_before,
        "score_after": v.score_after,
        "visit_score": _visit_score(v) if v.score_before is not None else None,
        "darts_thrown": v.darts_thrown,
        "is_bust": v.is_bust,
        "is_checkout": v.is_checkout,
        "marks": v.marks_scored,
        "points": v.cricket_points_scored,
        "throws": json.loads(v.throws_json or "[]"),
    }


def build_match_stats(session: Session, match: Match) -> dict:
    participants = (
        session.query(MatchParticipant)
        .filter_by(match_id=match.id)
        .order_by(MatchParticipant.side_index, MatchParticipant.slot_index)
        .all()
    )
    names = {
        p.id: p.name
        for p in session.query(Player).filter(Player.id.in_([pt.player_id for pt in participants])).all()
    }

    legs = (
        session.query(Leg).filter_by(match_id=match.id).order_by(Leg.set_number, Leg.leg_number, Leg.id).all()
    )
    legs_by_id = {l.id: l for l in legs}
    visits = (
        session.query(Visit).filter(Visit.leg_id.in_(list(legs_by_id))).order_by(Visit.visit_number, Visit.id).all()
        if legs_by_id
        else []
    )

    side_players: list[list[dict]] = [[] for _ in range(match.side_count)]
    players = []
    for pt in participants:
        info = {"player_id": pt.player_id, "name": names.get(pt.player_id, "?")}
        side_players[pt.side_index].append(info)
        mine = [v for v in visits if v.player_id == pt.player_id and v.side_index == pt.side_index]
        players.append(
            {
                **info,
                "side_index": pt.side_index,
                "slot_index": pt.slot_index,
                **_player_stats(mine, legs_by_id, pt.player_id),
            }
        )

    return {
        "sides": [{"side_index": i, "players": ps} for i, ps in enumerate(side_players)],
        "players": players,
        "legs": [
            {
                "leg_number": l.leg_number,
                "set_number": l.set_number,
                "starting_side_index": l.starting_side_index,
                "winner_side_index": l.winner_side_index,
                "checkout_score": l.checkout_score,
                "cricket_points": l.cricket_points,
                "darts_used": l.darts_used,
                "visits": [_visit_out(v) for v in visits if v.leg_id == l.id],
            }
            for l in legs
        ],
    }
