"""ORM schema for players and match/leg/visit history.

Phase 2+ scope: players + standalone matches (no tournaments yet - those
columns/tables get added once Phase 3 actually needs them, per the
project's own no-premature-schema convention documented in the README).

Matches support 2-4 players, either free-for-all (each player is their own
side) or fixed 2v2 teams (two sides of two players each) - see
`MatchParticipant`. A "side" is the actual competing unit (1 or 2 players
sharing one running score / cricket board); `game_logic.MatchRunner` is the
single source of truth for how many sides a match has and who's in each.
"""
from __future__ import annotations

import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class PlayerStats(Base):
    __tablename__ = "player_stats"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    game_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="x01")
    variant_key: Mapped[str] = mapped_column(String(20), nullable=False, default="overall")
    three_dart_avg: Mapped[float] = mapped_column(default=0.0)
    marks_per_round: Mapped[float] = mapped_column(default=0.0)
    legs_played: Mapped[int] = mapped_column(Integer, default=0)
    legs_won: Mapped[int] = mapped_column(Integer, default=0)
    matches_played: Mapped[int] = mapped_column(Integer, default=0)
    matches_won: Mapped[int] = mapped_column(Integer, default=0)
    matches_lost: Mapped[int] = mapped_column(Integer, default=0)
    best_finish: Mapped[int] = mapped_column(Integer, default=0)
    count_180: Mapped[int] = mapped_column(Integer, default=0)


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="x01")
    team_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    side_count: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    x01_start_score: Mapped[int] = mapped_column(Integer, nullable=False, default=501)
    x01_in: Mapped[str] = mapped_column(String(10), nullable=False, default="straight", server_default="straight")
    x01_out: Mapped[str] = mapped_column(String(10), nullable=False, default="double", server_default="double")
    legs_to_win: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sets_to_win: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    cricket_cutthroat: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Vor dem ersten Leg ausbullen (Wurfreihenfolge); aus beim Rematch und im Training.
    bull_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="scheduled")
    winner_side_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    winner_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), nullable=True)
    tournament_match_id: Mapped[int | None] = mapped_column(ForeignKey("tournament_matches.id"), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)

    participants: Mapped[list["MatchParticipant"]] = relationship(
        back_populates="match", cascade="all, delete-orphan", order_by="MatchParticipant.side_index, MatchParticipant.slot_index"
    )
    legs: Mapped[list["Leg"]] = relationship(back_populates="match", cascade="all, delete-orphan")


class MatchParticipant(Base):
    """One player's seat in a match: which side they're on (0-3) and, for
    team matches, which slot within that side (0 or 1) - the slot order is
    what decides team throw rotation (A1, B1, A2, B2, ...)."""

    __tablename__ = "match_participants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), nullable=False)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    side_index: Mapped[int] = mapped_column(Integer, nullable=False)
    slot_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    match: Mapped[Match] = relationship(back_populates="participants")


class Leg(Base):
    __tablename__ = "legs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), nullable=False)
    leg_number: Mapped[int] = mapped_column(Integer, nullable=False)
    set_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    starting_side_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    winner_side_index: Mapped[int] = mapped_column(Integer, nullable=False)
    winner_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), nullable=True)
    checkout_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cricket_points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    darts_used: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    match: Mapped[Match] = relationship(back_populates="legs")
    visits: Mapped[list["Visit"]] = relationship(back_populates="leg", cascade="all, delete-orphan")


class Visit(Base):
    __tablename__ = "visits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    leg_id: Mapped[int] = mapped_column(ForeignKey("legs.id"), nullable=False)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    side_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    visit_number: Mapped[int] = mapped_column(Integer, nullable=False)
    darts_thrown: Mapped[int] = mapped_column(Integer, nullable=False)
    # x01
    score_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    score_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_bust: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_checkout: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # cricket
    cricket_points_scored: Mapped[int | None] = mapped_column(Integer, nullable=True)
    marks_scored: Mapped[int | None] = mapped_column(Integer, nullable=True)
    throws_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")

    leg: Mapped[Leg] = relationship(back_populates="visits")


class Tournament(Base):
    """A tournament is x01-only, solo-players-only (no teams) - see
    tournament_logic.py for the bracket/league-generation algorithms. Each
    played tournament match is a regular `Match` row tagged via
    `Match.tournament_match_id`, so the entire existing live-match/Scoreboard
    pipeline is reused unchanged; a tournament is purely bracket/standings
    bookkeeping layered on top of it."""

    __tablename__ = "tournaments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    format: Mapped[str] = mapped_column(String(20), nullable=False)  # "knockout" | "league"
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="scheduled")
    x01_start_score: Mapped[int] = mapped_column(Integer, nullable=False, default=501)
    x01_in: Mapped[str] = mapped_column(String(10), nullable=False, default="straight", server_default="straight")
    x01_out: Mapped[str] = mapped_column(String(10), nullable=False, default="double", server_default="double")
    legs_to_win: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    playoff_size: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    winner_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)

    participants: Mapped[list["TournamentParticipant"]] = relationship(
        back_populates="tournament", cascade="all, delete-orphan", order_by="TournamentParticipant.seed"
    )
    matches: Mapped[list["TournamentMatch"]] = relationship(
        back_populates="tournament",
        cascade="all, delete-orphan",
        order_by="TournamentMatch.stage, TournamentMatch.round_number, TournamentMatch.slot",
    )


class TournamentParticipant(Base):
    __tablename__ = "tournament_participants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id"), nullable=False)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)

    tournament: Mapped[Tournament] = relationship(back_populates="participants")


class TournamentMatch(Base):
    """One cell of the bracket (`stage='bracket'` for pure knockout
    tournaments, `stage='playoff'` for a league's finals bracket) or one
    round-robin pairing (`stage='league'`). `round_number`/`slot` place it in
    the bracket tree: a completed match's winner feeds into
    round_number+1, slot=slot//2 of the same stage (see
    tournament_logic.advance_winner)."""

    __tablename__ = "tournament_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id"), nullable=False)
    stage: Mapped[str] = mapped_column(String(20), nullable=False)  # "league" | "bracket" | "playoff"
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    slot: Mapped[int] = mapped_column(Integer, nullable=False)
    player1_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), nullable=True)
    player2_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), nullable=True)
    match_id: Mapped[int | None] = mapped_column(ForeignKey("matches.id"), nullable=True)
    winner_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")

    tournament: Mapped[Tournament] = relationship(back_populates="matches")
