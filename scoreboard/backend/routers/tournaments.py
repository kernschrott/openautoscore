from __future__ import annotations

import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import tournament_logic
from ..db import session_scope
from ..models import Match, MatchParticipant, Player, Tournament, TournamentMatch, TournamentParticipant

router = APIRouter(prefix="/api/tournaments", tags=["tournaments"])

VALID_FORMATS = {"knockout", "league"}
VALID_IN_OUT = {"straight", "double", "master"}


class TournamentIn(BaseModel):
    name: str
    format: str
    player_ids: list[int]
    x01_start_score: int = 501
    x01_in: str = "straight"
    x01_out: str = "double"
    legs_to_win: int = 1
    playoff_size: int = 4


def _name_map(session, ids: set[int]) -> dict[int, str]:
    ids.discard(None)
    if not ids:
        return {}
    return {p.id: p.name for p in session.query(Player).filter(Player.id.in_(ids)).all()}


def _match_out(tm: TournamentMatch, names: dict[int, str]) -> dict:
    return {
        "id": tm.id,
        "stage": tm.stage,
        "round_number": tm.round_number,
        "slot": tm.slot,
        "player1_id": tm.player1_id,
        "player1_name": names.get(tm.player1_id),
        "player2_id": tm.player2_id,
        "player2_name": names.get(tm.player2_id),
        "match_id": tm.match_id,
        "winner_id": tm.winner_id,
        "winner_name": names.get(tm.winner_id),
        "status": tm.status,
    }


def _to_out(session, tournament: Tournament) -> dict:
    ids: set[int] = {tournament.winner_id}
    for p in tournament.participants:
        ids.add(p.player_id)
    for m in tournament.matches:
        ids.update({m.player1_id, m.player2_id, m.winner_id})
    names = _name_map(session, ids)

    standings = None
    if tournament.format == "league":
        standings = tournament_logic.compute_standings(session, tournament.id)
        for row in standings:
            row["name"] = names.get(row["player_id"])

    return {
        "id": tournament.id,
        "name": tournament.name,
        "format": tournament.format,
        "status": tournament.status,
        "x01_start_score": tournament.x01_start_score,
        "x01_in": tournament.x01_in,
        "x01_out": tournament.x01_out,
        "legs_to_win": tournament.legs_to_win,
        "playoff_size": tournament.playoff_size,
        "winner_id": tournament.winner_id,
        "winner_name": names.get(tournament.winner_id),
        "created_at": tournament.created_at.isoformat() if tournament.created_at else None,
        "completed_at": tournament.completed_at.isoformat() if tournament.completed_at else None,
        "participants": [
            {"player_id": p.player_id, "name": names.get(p.player_id), "seed": p.seed} for p in tournament.participants
        ],
        "matches": [_match_out(m, names) for m in tournament.matches],
        "standings": standings,
    }


@router.post("", status_code=201)
def create_tournament(body: TournamentIn) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Name darf nicht leer sein")
    if body.x01_in not in VALID_IN_OUT or body.x01_out not in VALID_IN_OUT:
        raise HTTPException(422, "Ungueltige In/Out-Regel (straight, double oder master)")
    if body.format not in VALID_FORMATS:
        raise HTTPException(422, f"Unbekanntes Format: {body.format}")
    if len(set(body.player_ids)) != len(body.player_ids):
        raise HTTPException(422, "Ein Spieler kann nicht mehrfach antreten")
    if len(body.player_ids) < 3:
        raise HTTPException(422, "Mindestens 3 Spieler nötig")
    if body.format == "league" and body.playoff_size < 2:
        raise HTTPException(422, "Playoff-Größe muss mindestens 2 sein")

    with session_scope() as session:
        for pid in body.player_ids:
            if session.get(Player, pid) is None:
                raise HTTPException(422, f"Spieler {pid} existiert nicht")

        tournament = Tournament(
            name=name,
            format=body.format,
            x01_start_score=body.x01_start_score,
            x01_in=body.x01_in,
            x01_out=body.x01_out,
            legs_to_win=body.legs_to_win,
            playoff_size=body.playoff_size,
            status="in_progress",
        )
        session.add(tournament)
        session.flush()

        for seed, pid in enumerate(body.player_ids, start=1):
            session.add(TournamentParticipant(tournament_id=tournament.id, player_id=pid, seed=seed))
        session.flush()

        tournament_logic.create_tournament_matches(session, tournament, body.player_ids)
        session.flush()
        session.refresh(tournament)
        return _to_out(session, tournament)


@router.get("")
def list_tournaments() -> list[dict]:
    with session_scope() as session:
        tournaments = session.query(Tournament).order_by(Tournament.created_at.desc()).all()
        return [_to_out(session, t) for t in tournaments]


@router.get("/{tournament_id}")
def get_tournament(tournament_id: int) -> dict:
    with session_scope() as session:
        tournament = session.get(Tournament, tournament_id)
        if tournament is None:
            raise HTTPException(404, "Turnier nicht gefunden")
        return _to_out(session, tournament)


@router.post("/{tournament_id}/matches/{tournament_match_id}/create-match", status_code=201)
def create_tournament_match(tournament_id: int, tournament_match_id: int) -> dict:
    with session_scope() as session:
        tm = session.get(TournamentMatch, tournament_match_id)
        if tm is None or tm.tournament_id != tournament_id:
            raise HTTPException(404, "Turnier-Match nicht gefunden")
        if tm.status != "ready":
            raise HTTPException(409, "Dieses Match ist noch nicht spielbereit")
        if tm.match_id is not None:
            raise HTTPException(409, "Für dieses Turnier-Match existiert bereits ein Match")

        tournament = session.get(Tournament, tournament_id)
        match = Match(
            mode="x01",
            team_mode=False,
            side_count=2,
            x01_start_score=tournament.x01_start_score,
            x01_in=tournament.x01_in,
            x01_out=tournament.x01_out,
            legs_to_win=tournament.legs_to_win,
            sets_to_win=1,
            tournament_match_id=tm.id,
        )
        session.add(match)
        session.flush()
        session.add(MatchParticipant(match_id=match.id, player_id=tm.player1_id, side_index=0, slot_index=0))
        session.add(MatchParticipant(match_id=match.id, player_id=tm.player2_id, side_index=1, slot_index=0))
        tm.match_id = match.id
        session.flush()
        return {"match_id": match.id}


@router.post("/{tournament_id}/abort")
def abort_tournament(tournament_id: int) -> dict:
    with session_scope() as session:
        tournament = session.get(Tournament, tournament_id)
        if tournament is None:
            raise HTTPException(404, "Turnier nicht gefunden")
        tournament.status = "aborted"
        tournament.completed_at = datetime.datetime.now(datetime.timezone.utc)
        session.flush()
        session.refresh(tournament)
        return _to_out(session, tournament)
