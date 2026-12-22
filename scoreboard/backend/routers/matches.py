from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import session_scope
from ..match_stats import build_match_stats
from ..models import Match, MatchParticipant, Player

router = APIRouter(prefix="/api/matches", tags=["matches"])

VALID_MODES = {"x01", "cricket"}
VALID_IN_OUT = {"straight", "double", "master"}


class SideIn(BaseModel):
    player_ids: list[int]


class MatchIn(BaseModel):
    mode: str = "x01"
    sides: list[SideIn]
    x01_start_score: int = 501
    x01_in: str = "straight"
    x01_out: str = "double"
    legs_to_win: int = 1
    sets_to_win: int = 1
    cricket_cutthroat: bool = False
    bull_out: bool = True


def _to_out(match: Match) -> dict:
    sides: list[list[int]] = [[] for _ in range(match.side_count)]
    for p in match.participants:
        sides[p.side_index].append(p.player_id)
    return {
        "id": match.id,
        "mode": match.mode,
        "team_mode": match.team_mode,
        "side_count": match.side_count,
        "sides": sides,
        "x01_start_score": match.x01_start_score,
        "x01_in": match.x01_in,
        "x01_out": match.x01_out,
        "legs_to_win": match.legs_to_win,
        "sets_to_win": match.sets_to_win,
        "cricket_cutthroat": match.cricket_cutthroat,
        "bull_out": match.bull_out,
        "status": match.status,
        "winner_side_index": match.winner_side_index,
        "winner_id": match.winner_id,
        "created_at": match.created_at.isoformat() if match.created_at else None,
        "completed_at": match.completed_at.isoformat() if match.completed_at else None,
    }


@router.post("", status_code=201)
def create_match(body: MatchIn) -> dict:
    if body.mode not in VALID_MODES:
        raise HTTPException(422, f"Unbekannter Spielmodus: {body.mode}")
    if body.x01_in not in VALID_IN_OUT or body.x01_out not in VALID_IN_OUT:
        raise HTTPException(422, "Ungueltige In/Out-Regel (straight, double oder master)")
    if not (1 <= len(body.sides) <= 4):
        raise HTTPException(422, "Es muessen 1 bis 4 Seiten antreten (1 = Training)")

    sizes = {len(s.player_ids) for s in body.sides}
    if sizes - {1, 2}:
        raise HTTPException(422, "Jede Seite braucht 1 oder 2 Spieler")
    team_mode = 2 in sizes
    if team_mode and (len(sizes) > 1 or len(body.sides) != 2):
        raise HTTPException(422, "Team-Modus ist nur als 2 Teams à 2 Spieler moeglich")

    all_ids = [pid for s in body.sides for pid in s.player_ids]
    if len(all_ids) != len(set(all_ids)):
        raise HTTPException(422, "Ein Spieler kann nicht mehrfach antreten")

    with session_scope() as session:
        for pid in all_ids:
            if session.get(Player, pid) is None:
                raise HTTPException(422, f"Spieler {pid} existiert nicht")

        match = Match(
            mode=body.mode,
            team_mode=team_mode,
            side_count=len(body.sides),
            x01_start_score=body.x01_start_score,
            x01_in=body.x01_in,
            x01_out=body.x01_out,
            legs_to_win=body.legs_to_win,
            sets_to_win=body.sets_to_win,
            cricket_cutthroat=body.cricket_cutthroat,
            bull_out=body.bull_out,
        )
        session.add(match)
        session.flush()

        for side_idx, side in enumerate(body.sides):
            for slot_idx, pid in enumerate(side.player_ids):
                session.add(
                    MatchParticipant(match_id=match.id, player_id=pid, side_index=side_idx, slot_index=slot_idx)
                )
        session.flush()
        return _to_out(match)


@router.get("")
def list_matches(status: str | None = None) -> list[dict]:
    with session_scope() as session:
        query = session.query(Match)
        if status:
            query = query.filter(Match.status == status)
        return [_to_out(m) for m in query.order_by(Match.created_at.desc()).all()]


@router.get("/{match_id}")
def get_match(match_id: int) -> dict:
    with session_scope() as session:
        match = session.get(Match, match_id)
        if match is None:
            raise HTTPException(404, "Match nicht gefunden")
        return _to_out(match)


@router.get("/{match_id}/stats")
def get_match_stats(match_id: int) -> dict:
    """Statistik, Legs und Aufnahmen eines Matches (Spielstatistik-Screen)."""
    with session_scope() as session:
        match = session.get(Match, match_id)
        if match is None:
            raise HTTPException(404, "Match nicht gefunden")
        return {"match": _to_out(match), **build_match_stats(session, match)}
