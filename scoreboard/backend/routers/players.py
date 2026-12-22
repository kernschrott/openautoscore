from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import session_scope
from ..models import Player, PlayerStats

router = APIRouter(prefix="/api/players", tags=["players"])


class PlayerIn(BaseModel):
    name: str


def _to_out(player: Player, stats: PlayerStats | None) -> dict:
    return {
        "id": player.id,
        "name": player.name,
        "active": player.active,
        "three_dart_avg": stats.three_dart_avg if stats else 0.0,
        "legs_played": stats.legs_played if stats else 0,
        "legs_won": stats.legs_won if stats else 0,
        "matches_played": stats.matches_played if stats else 0,
        "matches_won": stats.matches_won if stats else 0,
        "matches_lost": stats.matches_lost if stats else 0,
        "best_finish": stats.best_finish if stats else 0,
        "count_180": stats.count_180 if stats else 0,
    }


def _stats_for(session, player_id: int) -> PlayerStats | None:
    return (
        session.query(PlayerStats)
        .filter_by(player_id=player_id, game_mode="x01", variant_key="overall")
        .one_or_none()
    )


@router.get("")
def list_players(active: bool | None = None) -> list[dict]:
    with session_scope() as session:
        query = session.query(Player)
        if active is not None:
            query = query.filter(Player.active == active)
        players = query.order_by(Player.name).all()
        return [_to_out(p, _stats_for(session, p.id)) for p in players]


@router.post("", status_code=201)
def create_player(body: PlayerIn) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Name darf nicht leer sein")
    with session_scope() as session:
        player = Player(name=name)
        session.add(player)
        session.flush()
        return _to_out(player, None)


@router.get("/{player_id}")
def get_player(player_id: int) -> dict:
    with session_scope() as session:
        player = session.get(Player, player_id)
        if player is None:
            raise HTTPException(404, "Spieler nicht gefunden")
        return _to_out(player, _stats_for(session, player_id))


@router.put("/{player_id}")
def update_player(player_id: int, body: PlayerIn) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Name darf nicht leer sein")
    with session_scope() as session:
        player = session.get(Player, player_id)
        if player is None:
            raise HTTPException(404, "Spieler nicht gefunden")
        player.name = name
        session.flush()
        return _to_out(player, _stats_for(session, player_id))


@router.delete("/{player_id}", status_code=204)
def delete_player(player_id: int) -> None:
    with session_scope() as session:
        player = session.get(Player, player_id)
        if player is None:
            raise HTTPException(404, "Spieler nicht gefunden")
        player.active = False
