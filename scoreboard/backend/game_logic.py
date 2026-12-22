"""In-memory game state machine driven by raw board `state` events.

Supports x01 and Cricket, each played by 2-4 "sides": a side is the actual
competing unit (either one player, or - in team mode - a fixed 2-player
team sharing one running score / cricket board). Team throw order strictly
alternates between sides (A1, B1, A2, B2, ...); free-for-all matches with
3-4 individual sides just round-robin (P1, P2, P3, ...). See README.md's
"Spiellogik-Konventionen" section for the mode-agnostic contract every game
mode here has to honour (live score, fixed dart slots, correction window,
commit-at-reset, manual commit fallback) - all of it lives below and is
shared by both modes rather than duplicated.

Board events never carry a starting score, game mode, or player count -
all of that is owned entirely by this class. The running score/board is
derived locally from committed visits; a "Takeout" status transition always
ends dart-throwing for the visit (an early checkout/close can end a visit
after 1 or 2 darts, not just 3) - but the visit is only *committed* (score
permanently updated, turn passed on) once the subsequent "Throw
numThrows==0" reset event arrives.

The displayed board is live: it is recomputed from the side's last-committed
state minus/plus every dart thrown so far in the current visit, updating
after each single dart. Camera misreads happen - and occasionally a dart is
not detected at all, leaving a gap in the sequence rather than a wrong
value. Any of the (up to) three dart slots of the in-progress visit can
therefore be set or overridden (`correct_throw`) by index at any time up
until that commit point, whether or not the camera ever reported something
for that slot. The correction window spans the whole "Throw" -> "Takeout"
-> "Takeout in progress" sequence and only closes once the reset event
commits the visit.
"""
from __future__ import annotations

import copy
import math
import random
from dataclasses import dataclass, field

DARTS_PER_VISIT = 3

# Ausbullen: Radius des Double-Aussenrands (coords 1,0 = 170 mm) und der
# Abstand zur Mitte, unter dem zwei Darts als gleich weit gelten (neu werfen).
BOARD_RADIUS_MM = 170.0
BULL_OUT_TIE_MM = 3.0
# Per Kamera nur bis 3 Seiten: die Erkennung beginnt erst nach einem Takeout neu,
# alle Ausbull-Darts muessen also in eine Aufnahme passen. Bei 4 Seiten legt das
# Frontend die Reihenfolge von Hand fest (Reihenfolge der Seiten beim Anlegen).
MAX_BULL_OUT_SIDES = DARTS_PER_VISIT

CRICKET_TARGETS = ["20", "19", "18", "17", "16", "15", "B"]
CRICKET_VALUES = {"20": 20, "19": 19, "18": 18, "17": 17, "16": 16, "15": 15, "B": 25}


# Names the board may use for the bulls; everything downstream
# (scoring, cricket marks, frontend, achievements) only knows SB / DB.
_SINGLE_BULL_NAMES = {"SB", "S25", "25", "BULL"}
_DOUBLE_BULL_NAMES = {"DB", "D25", "50", "DBULL", "BULLSEYE"}


def normalize_segment(segment: dict) -> dict:
    """Map alternative bull spellings from the board to the canonical
    'SB' (multiplier 1) / 'DB' (multiplier 2); other segments unchanged."""
    name = str(segment.get("name", "")).upper()
    if name in _SINGLE_BULL_NAMES:
        return {**segment, "name": "SB", "multiplier": 1}
    if name in _DOUBLE_BULL_NAMES:
        return {**segment, "name": "DB", "multiplier": 2}
    return segment


def normalize_throws(throws: list) -> list:
    return [
        {**t, "segment": normalize_segment(t["segment"])} if isinstance(t, dict) and t.get("segment") else t
        for t in throws
    ]


def segment_value(segment: dict) -> int:
    name = segment.get("name", "0")
    multiplier = segment.get("multiplier", 0) or 0
    if name in ("SB", "DB"):
        base = 25
    elif name and name[0] in ("S", "D", "T") and name[1:].isdigit():
        base = int(name[1:])
    elif name.isdigit():
        base = int(name)
    else:
        base = 0
    return base * multiplier


def cricket_target(segment: dict) -> str | None:
    """Which of the 7 cricket numbers (or 'B' for bull) this segment hits,
    or None if it's outside the cricket board (e.g. S5, T7 - a miss for
    cricket purposes, standard house rule)."""
    name = segment.get("name", "")
    if name in ("SB", "DB"):
        return "B"
    if name and name[0] in ("S", "D", "T") and name[1:].isdigit():
        return name[1:] if name[1:] in CRICKET_TARGETS else None
    return None


def cricket_marks(segment: dict) -> int:
    name = segment.get("name", "")
    if name == "SB":
        return 1
    if name == "DB":
        return 2
    if name and name[0] in ("S", "D", "T"):
        return {"S": 1, "D": 2, "T": 3}[name[0]]
    return 0


@dataclass
class ParticipantState:
    player_id: int | None
    name: str
    count_180: int = 0


@dataclass
class SideState:
    participants: list[ParticipantState]
    remaining: int = 0
    marks: dict[str, int] = field(default_factory=lambda: {t: 0 for t in CRICKET_TARGETS})
    points: int = 0
    legs_won: int = 0
    sets_won: int = 0
    # x01: Ist die Seite im aktuellen Leg schon "drin" (Double/Master In)?
    opened: bool = True

    @property
    def name(self) -> str:
        return " & ".join(p.name for p in self.participants)


# x01 In/Out-Regeln: "straight" (jedes Feld), "double", "master" (Double oder Triple).
X01_IN_OUT_MODES = ("straight", "double", "master")
_MULTIPLIERS_FOR = {"straight": (0, 1, 2, 3), "double": (2,), "master": (2, 3)}


def dart_satisfies(rule: str, segment: dict) -> bool:
    """Erfuellt dieser Dart die In- bzw. Out-Regel? (Bull: SB = Single, DB = Double.)"""
    return (segment.get("multiplier", 0) or 0) in _MULTIPLIERS_FOR[rule]


def _round_mm(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def bull_rank(segment: dict) -> int:
    """Grobe Rangfolge eines Ausbull-Darts nach Ring: DB 0, SB 1, anderes Feld 2, Miss 3."""
    name = segment.get("name", "")
    if name == "DB":
        return 0
    if name == "SB":
        return 1
    return 2 if (segment.get("multiplier", 0) or 0) > 0 else 3


def bull_distance_mm(throw: dict) -> float | None:
    """Abstand zur Mitte aus `coords`, oder None ohne Koordinaten (z.B. Korrektur ueber die Liste)."""
    coords = throw.get("coords")
    if not isinstance(coords, dict) or coords.get("x") is None or coords.get("y") is None:
        return None
    return math.hypot(coords["x"], coords["y"]) * BOARD_RADIUS_MM


def rank_bull_out(entries: list[tuple[int, dict]]) -> list[list[int]]:
    """Ordnet die Ausbull-Darts (Seite, Wurf) und liefert die Seiten als Gruppen
    in Reihenfolge; eine Gruppe mit mehr als einer Seite ist ein Gleichstand.
    Verschiedene Ringe (DB vor SB vor Rest vor Miss) entscheiden immer. Im selben
    Ring entscheidet der Abstand, Gleichstand unter BULL_OUT_TIE_MM. Fehlt einem
    Dart der Abstand, ist sein ganzer Ring ein Gleichstand. Innerhalb einer
    Gruppe bleibt die bisherige Wurfreihenfolge."""
    position = {side: i for i, (side, _) in enumerate(entries)}
    by_rank: dict[int, list[tuple[int, float | None]]] = {}
    for side, throw in entries:
        by_rank.setdefault(bull_rank(throw["segment"]), []).append((side, bull_distance_mm(throw)))

    groups: list[list[int]] = []
    for rank in sorted(by_rank):
        members = by_rank[rank]
        if any(d is None for _, d in members):
            groups.append([side for side, _ in members])
            continue
        members.sort(key=lambda m: m[1])
        current = [members[0][0]]
        for (_, prev_d), (side, d) in zip(members, members[1:]):
            if d - prev_d < BULL_OUT_TIE_MM:
                current.append(side)
            else:
                groups.append(current)
                current = [side]
        groups.append(current)
    return [sorted(g, key=position.__getitem__) for g in groups]


BOARD_SERVICE_STATES = {"Stopping": "stopping", "Stopped": "stopped", "Starting": "starting"}


class MatchRunner:
    def __init__(self, start_score: int = 501):
        self.connected = False
        # Zustand des Board-Dienstes aus dessen `state`-Events: None = noch
        # unbekannt (der Dienst meldet seinen Zustand nicht beim Verbinden),
        # sonst "stopping" | "stopped" | "starting" | "running".
        self.board_state: str | None = None
        # Fuer `dart_detected` (Detection-Check im Menue): Darts des laufenden
        # Board-Durchgangs, die schon gemeldet wurden, und eine Zaehl-ID.
        self.last_correction: dict | None = None
        self._detected_darts = 0
        self._detected_id = 0
        self._detected_segment: str | None = None
        self._rng = random.Random()
        # Undo (#43): letzter Board-Stand, der waehrend der Korrektur nicht uebernommen wurde.
        self._held_board_state: dict | None = None
        self.to_idle(start_score)

    def configure(self, start_score: int) -> dict:
        """Reset to idle/demo mode: two generic x01 players, endless
        single-leg race - unchanged for anyone opening the live view with
        no real match started yet."""
        self.start_score = start_score
        self.x01_in = "straight"
        self.x01_out = "double"
        self.mode = "x01"
        self.team_mode = False
        self.side_count = 2
        self.cricket_cutthroat = False
        self.match_active = False
        # True between a completed match and the next load_match()/configure():
        # the winner screen stays up and board events must not be counted.
        self.match_finished = False
        self.match_id: int | None = None
        self.tournament_match = False
        self.legs_to_win = 1
        self.sets_to_win = 1
        # Every committed visit of the whole match (all legs so far, not
        # just the current one), keyed by (side_index, slot_index) "seat" -
        # source for the live 3-dart-average / marks-per-round stats shown
        # on the scoreboard while playing. Reset on configure()/load_match().
        self.match_visits: list[dict] = []
        self.sides: list[SideState] = [
            SideState(participants=[ParticipantState(None, f"Spieler {i + 1}")]) for i in range(2)
        ]
        self._default_order()
        self.bull_out: dict | None = None
        self.rotation = self._build_rotation()
        self._reset_leg(new_leg_number=1, leg_start_pos=0)
        self.set_number = 1
        return self.snapshot()

    def load_match(
        self,
        match_id: int,
        mode: str,
        sides: list[list[tuple[int | None, str]]],
        start_score: int,
        legs_to_win: int,
        sets_to_win: int,
        cricket_cutthroat: bool = False,
        tournament_match: bool = False,
        x01_in: str = "straight",
        x01_out: str = "double",
        bull_out: bool = False,
    ) -> dict:
        """`sides`: 2-4 entries, each a list of 1 (solo) or 2 (team) (player_id, name)
        tuples - order within a side decides team throw rotation (A1 before A2).
        `tournament_match`: whether this match is tagged to a tournament bracket -
        exposed in the snapshot so the frontend can hide the "Rematch" option
        (a tournament's bracket already dictates the next match, a free-form
        rematch of just these two players doesn't make sense there).
        `bull_out`: vor dem ersten Leg ausbullen, das legt die Wurfreihenfolge
        fest (nur bei 2 bis MAX_BULL_OUT_SIDES Seiten, sonst ignoriert)."""
        self.start_score = start_score
        self.x01_in = x01_in
        self.x01_out = x01_out
        self.mode = mode
        self.cricket_cutthroat = cricket_cutthroat
        self.match_active = True
        self.match_finished = False
        self.match_id = match_id
        self.tournament_match = tournament_match
        self.legs_to_win = legs_to_win
        self.sets_to_win = sets_to_win
        self.match_visits = []
        self.sides = [
            SideState(participants=[ParticipantState(pid, name) for pid, name in side_players])
            for side_players in sides
        ]
        self.side_count = len(self.sides)
        self.team_mode = any(len(s.participants) > 1 for s in self.sides)
        self._default_order()
        self.bull_out = None
        self.rotation = self._build_rotation()
        self._reset_leg(new_leg_number=1, leg_start_pos=0)
        self.set_number = 1
        if bull_out and 1 < self.side_count <= MAX_BULL_OUT_SIDES:
            self._start_bull_out()
        return self.snapshot()

    def abort_match(self) -> dict:
        """Cancel whatever match is currently loaded and fall back to idle
        mode. The caller (app.py) is responsible for marking the match
        'aborted' in the database using the match_id it already knows -
        MatchRunner itself doesn't touch the DB."""
        return self.to_idle()

    def to_idle(self, start_score: int | None = None) -> dict:
        """No match loaded and nothing counts: board events are ignored until
        the next load_match()/configure(). Used at startup and after an abort
        so a stray demo match doesn't show up behind the menu."""
        self.configure(self.start_score if start_score is None else start_score)
        self.match_finished = True
        return self.snapshot()

    def _default_order(self) -> None:
        """Wurfreihenfolge wie angelegt: Seiten in Index-Reihenfolge, im Team
        Slot 0 vor Slot 1. Das Ausbullen ordnet nur diese Listen um, nie die
        Seiten-Indizes selbst (die stehen so in der DB)."""
        self.side_order = list(range(len(self.sides)))
        self.slot_orders = [list(range(len(s.participants))) for s in self.sides]

    def _build_rotation(self) -> list[tuple[int, int]]:
        """Flat, fixed throw order as (side_index, slot_index) pairs. Solo
        sides (FFA, slot 0 only) just round-robin; team sides alternate
        with the other side(s) every single throw (A1, B1, A2, B2, ...)
        rather than clumping a team's two players together. Order of the
        sides and of the slots within a side: `side_order`/`slot_orders`."""
        max_len = max(len(s.participants) for s in self.sides)
        rotation: list[tuple[int, int]] = []
        for round_i in range(max_len):
            for side_idx in self.side_order:
                slots = self.slot_orders[side_idx]
                if round_i < len(slots):
                    rotation.append((side_idx, slots[round_i]))
        return rotation

    # --- Ausbullen -------------------------------------------------------
    #
    # Vor dem ersten Leg wirft je Seite ein Spieler (im Team zufaellig gewaehlt)
    # einen Dart aufs Bull, alle in einer Board-Aufnahme (daher hoechstens
    # MAX_BULL_OUT_SIDES Seiten). Die Darts gehoeren der Reihe nach den Werfern;
    # Korrektur, Takeout und Commit laufen wie bei einer normalen Aufnahme. Liegen Seiten gleich weit (rank_bull_out), werfen nur
    # diese neu, bis jede Seite ihren Platz hat. Das Ergebnis ist die komplette
    # Reihenfolge (`side_order`); im Team beginnt der Spieler, der ausgebullt hat.

    def _start_bull_out(self) -> None:
        throwers = {i: self._rng.randrange(len(s.participants)) for i, s in enumerate(self.sides)}
        all_sides = list(range(len(self.sides)))
        self.bull_out = {
            "throwers": throwers,
            "groups": [all_sides],
            "group_idx": 0,
            "queue": all_sides,
            "results": [],
            "round": 1,
            "notice": None,
        }

    def _bull_out_slots_left(self) -> int:
        bo = self.bull_out
        return min(DARTS_PER_VISIT, len(bo["queue"]) - len(bo["results"]))

    def _bull_out_counted(self) -> list[dict]:
        """Darts der laufenden Aufnahme, die einem Werfer gehoeren: die
        luekenlos belegten Slots bis zur Zahl der noch offenen Werfer.
        Weitere Darts werden angezeigt, zaehlen aber nicht."""
        counted: list[dict] = []
        for t in self._effective_throws()[: self._bull_out_slots_left()]:
            if t is None:
                break
            counted.append(t)
        return counted

    def _bull_out_seat(self) -> tuple[int, int]:
        bo = self.bull_out
        filled = [i for i, t in enumerate(self._effective_throws()) if t is not None]
        pos = len(bo["results"]) + (filled[-1] + 1 if filled else 0)
        side_idx = bo["queue"][min(pos, len(bo["queue"]) - 1)]
        return side_idx, bo["throwers"][side_idx]

    def _bull_out_evaluation(self) -> dict:
        """Neutrale Auswertung waehrend des Ausbullens: nichts zaehlt fuer den Score."""
        side_idx, _ = self._current_seat()
        side = self.sides[side_idx]
        return {
            "throws": self._bull_out_counted(),
            "visit_value": 0,
            "remaining_after": side.remaining,
            "is_bust": False,
            "decides_leg": False,
            "opened_after": side.opened,
            "marks_after": dict(side.marks),
            "points_after": [s.points for s in self.sides],
            "marks_scored": 0,
        }

    def _bull_out_snapshot(self) -> dict | None:
        bo = self.bull_out
        if bo is None:
            return None
        live = self._effective_throws()
        on_turn_side, _ = self._current_seat()
        open_slots = self._bull_out_slots_left()
        throwers = []
        for pos, side_idx in enumerate(bo["queue"]):
            done = len(bo["results"])
            throw = bo["results"][pos] if pos < done else (live[pos - done] if pos - done < open_slots else None)
            slot = bo["throwers"][side_idx]
            throwers.append(
                {
                    "side_index": side_idx,
                    "slot_index": slot,
                    "name": self.sides[side_idx].name,
                    "player_name": self.sides[side_idx].participants[slot].name,
                    "throw": throw,
                    "distance_mm": None if throw is None else _round_mm(bull_distance_mm(throw)),
                    "on_turn": throw is None and side_idx == on_turn_side,
                }
            )
        return {
            "round": bo["round"],
            "groups": [
                {"side_indices": list(g), "resolved": len(g) == 1, "current": i == bo["group_idx"]}
                for i, g in enumerate(bo["groups"])
            ],
            "throwers": throwers,
            "notice": bo["notice"],
        }

    def _finalize_bull_out_visit(self) -> list[dict]:
        bo = self.bull_out
        messages: list[dict] = []
        bo["results"].extend(self._bull_out_counted())
        self._clear_visit()

        if len(bo["results"]) == len(bo["queue"]):
            entries = list(zip(bo["queue"], bo["results"]))
            ranked = rank_bull_out(entries)
            gi = bo["group_idx"]
            bo["groups"][gi : gi + 1] = ranked
            ties = [g for g in ranked if len(g) > 1]
            messages.append(
                {
                    "type": "bull_out_round",
                    "round": bo["round"],
                    "results": [
                        {
                            "side_index": side,
                            "name": self.sides[side].name,
                            "segment": throw["segment"],
                            "distance_mm": _round_mm(bull_distance_mm(throw)),
                        }
                        for side, throw in entries
                    ],
                    "ties": ties,
                }
            )
            bo["notice"] = (
                "Gleichstand: "
                + "; ".join(" und ".join(self.sides[s].name for s in g) for g in ties)
                + " – neu ausbullen"
                if ties
                else None
            )
            next_gi = next((i for i, g in enumerate(bo["groups"]) if len(g) > 1), None)
            if next_gi is None:
                messages.append(self._finish_bull_out())
            else:
                bo["group_idx"] = next_gi
                bo["queue"] = list(bo["groups"][next_gi])
                bo["results"] = []
                bo["round"] += 1

        messages.append(self.snapshot())
        return messages

    def _finish_bull_out(self) -> dict:
        bo = self.bull_out
        self.side_order = [g[0] for g in bo["groups"]]
        for side_idx, slot in bo["throwers"].items():
            slots = list(range(len(self.sides[side_idx].participants)))
            self.slot_orders[side_idx] = slots[slot:] + slots[:slot]
        self.bull_out = None
        self.rotation = self._build_rotation()
        self._reset_leg(new_leg_number=1, leg_start_pos=0)
        return {
            "type": "bull_out_completed",
            "order": list(self.side_order),
            "names": [self.sides[i].name for i in self.side_order],
        }

    def _reset_leg(self, new_leg_number: int, leg_start_pos: int) -> None:
        for side in self.sides:
            side.remaining = self.start_score
            side.marks = {t: 0 for t in CRICKET_TARGETS}
            side.points = 0
            side.opened = self.x01_in == "straight"
        self.leg_number = new_leg_number
        self.leg_start_pos = leg_start_pos
        self.turn_pos = leg_start_pos
        self._leg_visits = []
        # Undo (#43) nur innerhalb des Legs: ein beendetes Leg steht schon in der DB.
        self._undo_point: dict | None = None
        self._clear_visit()

    def _clear_visit(self) -> None:
        self.raw_current_throws = []
        self.throw_overrides = {}
        self.visit_ready_to_commit = False
        self.takeout_active = False
        # True, solange eine zurueckgenommene Aufnahme korrigiert wird (undo_last_visit):
        # Board-Events zaehlen dann nicht, gewertet wird erst ueber commit_takeout.
        self.undo_active = False

    # --- Undo (#43): letzte Aufnahme zuruecknehmen --------------------------
    #
    # Vor jedem Commit wird der Zustand gemerkt (Seiten, Zug, Aufnahmen, Darts). Undo stellt ihn
    # wieder her: der vorige Spieler ist wieder dran, seine Darts sind korrigierbar und werden mit
    # "Takeout bestaetigen" neu gewertet. Nur ein Schritt (bis zum letzten Spieler), nur im
    # laufenden Leg und nur, solange in der laufenden Aufnahme noch kein Dart steckt.

    def _capture_undo_point(self) -> dict:
        side_idx, slot_idx = self._current_seat()
        return {
            "sides": copy.deepcopy(self.sides),
            "turn_pos": self.turn_pos,
            "leg_visits": len(self._leg_visits),
            "match_visits": len(self.match_visits),
            "raw": list(self.raw_current_throws),
            "overrides": dict(self.throw_overrides),
            "player_name": self.sides[side_idx].participants[slot_idx].name,
        }

    def can_undo(self) -> bool:
        return (
            self._undo_point is not None
            and self.match_active
            and not self.match_finished
            and self.bull_out is None
            and not self.undo_active
            and all(t is None for t in self._effective_throws())
        )

    def undo_last_visit(self) -> dict | None:
        """Nimmt die zuletzt gewertete Aufnahme zurueck (siehe oben). None, wenn das gerade
        nicht geht (kein Schritt gemerkt, Dart in der laufenden Aufnahme, Match vorbei ...)."""
        if not self.can_undo():
            return None
        point = self._undo_point
        self.sides = point["sides"]
        self.turn_pos = point["turn_pos"]
        del self._leg_visits[point["leg_visits"]:]
        del self.match_visits[point["match_visits"]:]
        self._clear_visit()
        self.raw_current_throws = point["raw"]
        self.throw_overrides = point["overrides"]
        self.undo_active = True
        self._held_board_state = None
        self._undo_point = None  # nur ein Schritt zurueck
        return self.snapshot()

    def _switch_turn(self) -> None:
        self.turn_pos = (self.turn_pos + 1) % len(self.rotation)
        self._clear_visit()

    def _current_seat(self) -> tuple[int, int]:
        if self.bull_out is not None:
            return self._bull_out_seat()
        return self.rotation[self.turn_pos]

    def _current_side(self) -> SideState:
        return self.sides[self._current_seat()[0]]

    def _current_participant(self) -> ParticipantState:
        side_idx, slot_idx = self._current_seat()
        return self.sides[side_idx].participants[slot_idx]

    def _effective_throws(self) -> list[dict | None]:
        """The visit's darts, padded to DARTS_PER_VISIT slots. A slot is
        None when the camera hasn't reported anything for it and it
        hasn't been manually filled in either - a genuine gap, not a
        wrong reading."""
        result: list[dict | None] = []
        for i in range(DARTS_PER_VISIT):
            override = self.throw_overrides.get(i)
            if override is not None:
                result.append(override)
            elif i < len(self.raw_current_throws):
                result.append(self.raw_current_throws[i])
            else:
                result.append(None)
        return result

    def correct_throw(
        self, index: int, name: str, multiplier: int, coords: dict | None = None
    ) -> dict | None:
        """`coords` (optional): der Punkt, auf den auf der virtuellen Scheibe
        getippt wurde - nur zur Anzeige, die Wertung haengt allein an
        name/multiplier."""
        if self.match_finished or index < 0 or index >= DARTS_PER_VISIT:
            return None
        # Fuer das Debug-Protokoll (debug_log): was die Erkennung gemeldet hat (mit `ref`), was daraus wurde.
        raw = self.raw_current_throws[index] if index < len(self.raw_current_throws) else None
        detected = raw.get("segment", {}).get("name") if isinstance(raw, dict) else None
        self.last_correction = {
            "index": index, "ref": raw.get("ref") if isinstance(raw, dict) else None, "detected": detected,
            "corrected": name, "multiplier": multiplier, "coords": coords,
        }
        override: dict = {"segment": {"name": name, "multiplier": multiplier}}
        if coords is not None:
            override["coords"] = {"x": coords["x"], "y": coords["y"]}
        self.throw_overrides[index] = override
        return self.snapshot()

    def _others_open(self, target: str, side_idx: int) -> bool:
        return any(i != side_idx and self.sides[i].marks[target] < 3 for i in range(len(self.sides)))

    def _evaluate_x01_visit(self) -> dict:
        throws = [t for t in self._effective_throws() if t is not None]
        side = self._current_side()
        # Darts vor dem "In" (Double/Master In) zaehlen 0. Das Leg ist vorbei,
        # sobald ein Dart gueltig auscheckt: spaeter erkannte Darts zaehlen nicht,
        # sonst wuerden sie den Checkout zum Bust machen.
        opened = side.opened
        running = side.remaining
        visit_value = 0
        kept: list[dict] = []
        for t in throws:
            kept.append(t)
            segment = t["segment"]
            if not opened:
                if not dart_satisfies(self.x01_in, segment):
                    continue
                opened = True
            value = segment_value(segment)
            running -= value
            visit_value += value
            if running == 0 and dart_satisfies(self.x01_out, segment):
                break
        throws = kept
        last_segment = throws[-1]["segment"] if throws else {}
        remaining_after = side.remaining - visit_value
        must_finish_on_double = self.x01_out != "straight"
        is_bust = bool(throws) and (
            remaining_after < 0
            or (remaining_after == 1 and must_finish_on_double)
            or (remaining_after == 0 and not dart_satisfies(self.x01_out, last_segment))
        )
        is_checkout = bool(throws) and remaining_after == 0 and not is_bust
        return {
            "throws": throws,
            "visit_value": visit_value,
            "remaining_after": remaining_after,
            "is_bust": is_bust,
            "decides_leg": is_checkout,
            "opened_after": opened,
        }

    def _evaluate_cricket_visit(self) -> dict:
        """Non-mutating: applies the in-progress visit's darts in order onto
        a *copy* of the current side's marks and every side's points (order
        matters - a dart that closes a number mid-visit makes a later dart
        on the same number in the same visit already scoreable). Opponents'
        committed marks are read but never touched here.

        Standard cricket: surplus marks on a closed number score for the
        thrower. Cut-throat: they score for every opponent that still has
        that number open instead, and the fewest points win."""
        throws = [t for t in self._effective_throws() if t is not None]
        side_idx, _ = self._current_seat()
        side = self.sides[side_idx]
        marks = dict(side.marks)
        points = [s.points for s in self.sides]
        marks_scored = 0
        visit_value = 0

        def score(target: str, surplus: int) -> None:
            nonlocal visit_value
            value = CRICKET_VALUES[target] * surplus
            if self.cricket_cutthroat:
                for i, other in enumerate(self.sides):
                    if i != side_idx and other.marks[target] < 3:
                        points[i] += value
                        visit_value += value
            elif self._others_open(target, side_idx):
                points[side_idx] += value
                visit_value += value

        def closed_and_ahead() -> bool:
            closed_all = all(marks[t] >= 3 for t in CRICKET_TARGETS)
            own = points[side_idx]
            other_points = [p for i, p in enumerate(points) if i != side_idx]
            if self.cricket_cutthroat:
                return closed_all and (not other_points or own <= min(other_points))
            return closed_all and (not other_points or own >= max(other_points))

        counted = 0
        for t in throws:
            target = cricket_target(t["segment"])
            if target is None:
                counted += 1
                continue
            add = cricket_marks(t["segment"])
            marks_scored += add
            current = marks[target]
            used = min(max(3 - current, 0), add)
            marks[target] = current + used
            if add - used > 0:
                score(target, add - used)
            # The leg is over the moment a dart decides it: later darts of
            # the visit don't count (same as a checkout in x01).
            if closed_and_ahead():
                counted += 1
                break
            counted += 1

        would_win = closed_and_ahead()
        throws = throws[:counted]

        return {
            "throws": throws,
            # Points dealt by this visit: to the thrower (standard) or to
            # the opponents combined (cut-throat).
            "visit_value": visit_value,
            "marks_after": marks,
            "points_after": points,
            "marks_scored": marks_scored,
            "decides_leg": would_win,
        }

    def _evaluate_current_visit(self) -> dict:
        """Non-mutating evaluation of the current side's in-progress visit:
        what would committing it right now produce? Single source of truth
        for bust/checkout (x01) and closing/points (cricket), shared by the
        live BUST stamp, the provisional-winner peek, and the real commit -
        nothing here mutates state or persists anything."""
        if self.bull_out is not None:
            return self._bull_out_evaluation()
        if self.mode == "cricket":
            return self._evaluate_cricket_visit()
        return self._evaluate_x01_visit()

    def _peek_match_winner(self) -> dict | None:
        """Would the in-progress visit, if committed right now, decide the
        whole match? Lets the frontend celebrate the instant a winning
        double (x01) or leg-deciding closer (cricket) lands, instead of
        waiting for the corrigible commit at the reset event. Recomputed on
        every snapshot, so a correction that changes the outcome (in either
        direction) is reflected immediately."""
        if not self.match_active:
            return None
        evaluation = self._evaluate_current_visit()
        if not evaluation["decides_leg"]:
            return None

        side_idx, _ = self._current_seat()
        side = self.sides[side_idx]
        would_win_set = (side.legs_won + 1) >= self.legs_to_win
        would_win_match = would_win_set and (side.sets_won + 1) >= self.sets_to_win
        if not would_win_match:
            return None

        participant = self._current_participant()
        return {"side_index": side_idx, "player_id": participant.player_id, "name": side.name}

    def _commit_visit(self) -> dict:
        evaluation = self._evaluate_current_visit()
        throws = evaluation["throws"]
        side_idx, slot_idx = self._current_seat()
        side = self.sides[side_idx]
        participant = side.participants[slot_idx]
        darts = len(throws)
        is_bust = evaluation.get("is_bust", False)
        decides_leg = evaluation["decides_leg"]

        if self.mode == "cricket":
            visit_value = evaluation["visit_value"]
            side.marks = evaluation["marks_after"]
            for s, points in zip(self.sides, evaluation["points_after"]):
                s.points = points
            score_before = None
            score_after = None
            marks_scored = evaluation["marks_scored"]
        else:
            visit_value = evaluation["visit_value"]
            score_before = side.remaining
            side.opened = evaluation["opened_after"]
            if not is_bust:
                side.remaining = evaluation["remaining_after"]
                if darts == 3 and visit_value == 180:
                    participant.count_180 += 1
            score_after = side.remaining
            marks_scored = None

        leg_winner = None
        if decides_leg:
            side.legs_won += 1
            leg_winner = side.name

        visit_record = {
            "player_id": participant.player_id,
            "seat": (side_idx, slot_idx),
            "side_index": side_idx,
            "visit_number": len(self._leg_visits) + 1,
            "score_before": score_before,
            "score_after": score_after,
            "darts_thrown": darts,
            "is_bust": is_bust,
            "is_checkout": decides_leg,
            "cricket_points_scored": visit_value if self.mode == "cricket" else None,
            "marks_scored": marks_scored,
            "throws": throws,
        }
        self._leg_visits.append(visit_record)
        self.match_visits.append(visit_record)

        return {
            "type": "visit_completed",
            "mode": self.mode,
            "side_index": side_idx,
            "player_id": participant.player_id,
            "player_name": participant.name,
            "side_name": side.name,
            "visit_score": visit_value,
            "darts_thrown": darts,
            "remaining": side.remaining if self.mode == "x01" else None,
            "points": side.points if self.mode == "cricket" else None,
            "is_bust": is_bust,
            "is_checkout": decides_leg,
            "leg_winner": leg_winner,
        }

    def _average_for(self, seat: tuple[int, int], leg_only: bool = False) -> float:
        """Live 3-dart average for the whole match so far: (points scored /
        darts thrown) * 3, updated after every committed visit - the same
        number TV coverage shows during play. A bust contributes 0 points
        (score_before == score_after) but its darts still count, matching
        the standard convention (and persistence._recompute_player_stats).
        `leg_only`: nur das laufende Leg (`_leg_visits`) statt des ganzen
        Matches. x01 only - cricket visits have score_before/after == None."""
        source = self._leg_visits if leg_only else self.match_visits
        visits = [v for v in source if v["seat"] == seat and v["score_before"] is not None]
        total_darts = sum(v["darts_thrown"] for v in visits)
        if total_darts == 0:
            return 0.0
        total_points = sum(v["score_before"] - v["score_after"] for v in visits)
        return round(total_points / total_darts * 3, 1)

    def _mpr_for(self, seat: tuple[int, int]) -> float:
        """Marks per round (the cricket equivalent of a 3-dart average):
        total marks scored (including marks that became bonus points,
        uncapped) divided by visits thrown. Cricket only."""
        visits = [v for v in self.match_visits if v["seat"] == seat and v["marks_scored"] is not None]
        if not visits:
            return 0.0
        total_marks = sum(v["marks_scored"] for v in visits)
        return round(total_marks / len(visits), 2)

    def snapshot(self) -> dict:
        evaluation = self._evaluate_current_visit()
        is_bust = evaluation.get("is_bust", False)
        provisional_winner = self._peek_match_winner()
        cur_side_idx, cur_slot_idx = self._current_seat()
        # Darts the evaluation dropped (thrown after a checkout) - same dict
        # objects as _effective_throws() returns, so identity is enough.
        counted = {id(t) for t in evaluation["throws"]}

        sides_out = []
        for side_idx, side in enumerate(self.sides):
            is_current_side = side_idx == cur_side_idx
            if self.mode == "cricket":
                marks = evaluation["marks_after"] if is_current_side else side.marks
                points = evaluation["points_after"][side_idx]
                remaining = None
            else:
                marks = None
                points = None
                if is_current_side and not is_bust:
                    remaining = max(0, side.remaining - evaluation["visit_value"])
                else:
                    remaining = side.remaining

            participants_out = []
            for slot_idx, p in enumerate(side.participants):
                seat = (side_idx, slot_idx)
                participants_out.append(
                    {
                        "player_id": p.player_id,
                        "name": p.name,
                        "count_180": p.count_180,
                        "average": self._average_for(seat),
                        "leg_average": self._average_for(seat, leg_only=True),
                        "mpr": self._mpr_for(seat),
                        "is_on_turn": is_current_side and slot_idx == cur_slot_idx,
                    }
                )

            sides_out.append(
                {
                    "side_index": side_idx,
                    "name": side.name,
                    "participants": participants_out,
                    "remaining": remaining,
                    "marks": marks,
                    "points": points,
                    "legs_won": side.legs_won,
                    "sets_won": side.sets_won,
                    "opened": evaluation["opened_after"] if is_current_side and self.mode == "x01" else side.opened,
                    "bust_pending": is_current_side and is_bust and not (self.match_finished or provisional_winner),
                }
            )

        current_throws = [
            None
            if t is None
            else {**t, "overridden": i in self.throw_overrides, "ignored": id(t) not in counted}
            for i, t in enumerate(self._effective_throws())
        ]
        return {
            "type": "match_state",
            "connected": self.connected,
            "board_state": self.board_state,
            "match_active": self.match_active,
            "match_id": self.match_id,
            "tournament_match": self.tournament_match,
            "mode": self.mode,
            "team_mode": self.team_mode,
            "cricket_targets": CRICKET_TARGETS,
            "cricket_cutthroat": self.cricket_cutthroat,
            "start_score": self.start_score,
            "x01_in": self.x01_in,
            "x01_out": self.x01_out,
            "leg_number": self.leg_number,
            "set_number": self.set_number,
            "legs_to_win": self.legs_to_win,
            "sets_to_win": self.sets_to_win,
            "provisional_winner": provisional_winner,
            "current_side_index": cur_side_idx,
            "current_slot_index": cur_slot_idx,
            "takeout_active": self.takeout_active,
            "current_throws": current_throws,
            "sides": sides_out,
            # Wurfreihenfolge der Seiten (nach dem Ausbullen), z.B. fuer das Rematch.
            "side_order": list(self.side_order),
            "bull_out": self._bull_out_snapshot(),
            # Undo (#43): ob "letzte Aufnahme zuruecknehmen" gerade geht und wessen Aufnahme das ist,
            # und ob gerade eine zurueckgenommene Aufnahme korrigiert wird.
            "can_undo": self.can_undo(),
            "undo_player": self._undo_point["player_name"] if self._undo_point else None,
            "undo_active": self.undo_active,
        }

    def set_connected(self, connected: bool) -> dict:
        self.connected = connected
        if not connected:
            self.board_state = None
        return self.snapshot()

    def handle_event(self, event: dict) -> list[dict]:
        if event.get("type") != "state":
            return []
        data = event.get("data", {})
        # Dienst-Zustand immer mitfuehren, auch wenn gerade nichts zaehlt.
        state_changed = self._track_board_state(data)
        messages = [] if self.match_finished else self._handle_state(data)
        if self.match_finished:
            messages.extend(self._detect_dart(data))
        if state_changed and not messages:
            messages.append(self.snapshot())
        return messages

    def _detect_dart(self, data: dict) -> list[dict]:
        """Meldet jeden neu erkannten Dart, solange kein Match zaehlt (Menue,
        Siegerscreen). Rein informativ: aendert keinen Spielzustand, dient
        nur dazu, die Dart-Erkennung des Boards sichtbar zu pruefen."""
        status = data.get("status", "")
        num_throws = data.get("numThrows", 0)
        if status == "Throw" and num_throws == 0:
            self._detected_darts = 0
            self._detected_segment = None
            return []
        if status not in ("Throw", "Takeout") or num_throws < self._detected_darts:
            return []
        throws = normalize_throws(data.get("throws", []))
        last = throws[-1] if throws else None
        if not isinstance(last, dict) or not last.get("segment"):
            return []
        name = last["segment"].get("name")
        # Gleiche Dartzahl, anderes Segment: der Board-Dienst hat den letzten Dart
        # nachtraeglich korrigiert (weitere Kamera, "Dart corrected"). Erneut melden.
        if num_throws == self._detected_darts and name == self._detected_segment:
            return []
        self._detected_darts = num_throws
        self._detected_segment = name
        self._detected_id += 1
        return [{"type": "dart_detected", "id": self._detected_id, "segment": last["segment"]}]

    def _track_board_state(self, data: dict) -> bool:
        status = data.get("status", "")
        if status in BOARD_SERVICE_STATES:
            new_state = BOARD_SERVICE_STATES[status]
        elif data.get("running", True):
            new_state = "running"
        else:
            new_state = "stopped"
        changed = new_state != self.board_state
        self.board_state = new_state
        return changed

    def _handle_state(self, data: dict) -> list[dict]:
        if self.undo_active:
            # Zurueckgenommene Aufnahme wird korrigiert: nichts vom Board uebernehmen, sonst
            # mischen sich Darts des naechsten Spielers hinein. Den letzten Stand merken und nach
            # dem Bestaetigen nachholen (commit_takeout), z.B. wenn der Naechste schon geworfen hat.
            self._held_board_state = data
            return []
        status = data.get("status", "")
        num_throws = data.get("numThrows", 0)
        throws = normalize_throws(data.get("throws", []))
        messages: list[dict] = []

        if status == "Throw" and num_throws > 0:
            self.raw_current_throws = throws
            messages.append(self.snapshot())

        elif status == "Takeout":
            self.raw_current_throws = throws
            self.visit_ready_to_commit = True
            messages.append(self.snapshot())

        elif status == "Takeout in progress":
            # The board only sends "Takeout" after the 3rd dart - when the
            # player pulls after 1-2 darts (e.g. an early bust), it jumps
            # straight here, so this also has to arm the commit. A takeout
            # with no dart at all (neither detected nor filled in) is left
            # alone, so a stray takeout can't skip a player's turn.
            self.takeout_active = True
            if any(t is not None for t in self._effective_throws()):
                self.visit_ready_to_commit = True
            messages.append(self.snapshot())

        elif status == "Throw" and num_throws == 0:
            if self.visit_ready_to_commit:
                messages.extend(self._finalize_visit())

        return messages

    def _finalize_visit(self) -> list[dict]:
        """Commit the in-progress visit and pass the turn on (or start the
        next leg/set/match on a checkout/close). Shared by the automatic
        event-driven path (once the board's reset event confirms the
        takeout) and the manual `commit_takeout` escape hatch below."""
        if self.bull_out is not None:
            return self._finalize_bull_out_visit()
        messages: list[dict] = []
        undo_point = self._capture_undo_point()
        visit_msg = self._commit_visit()
        messages.append(visit_msg)

        if visit_msg["is_checkout"]:
            self._undo_point = None  # Leg beendet und gleich gespeichert: kein Undo darueber hinweg
            side_idx = visit_msg["side_index"]
            winner_side = self.sides[side_idx]
            starting_side_idx = self.rotation[self.leg_start_pos][0]
            messages.append(
                {
                    "type": "leg_completed",
                    "match_id": self.match_id,
                    "leg_number": self.leg_number,
                    "set_number": self.set_number,
                    "starting_side_index": starting_side_idx,
                    "winner_side_index": side_idx,
                    "winner_player_id": visit_msg["player_id"],
                    "checkout_score": visit_msg["visit_score"] if self.mode == "x01" else None,
                    "cricket_points": winner_side.points if self.mode == "cricket" else None,
                    "darts_used": sum(v["darts_thrown"] for v in self._leg_visits if v["side_index"] == side_idx),
                    "visits": list(self._leg_visits),
                }
            )

            set_won = self.match_active and winner_side.legs_won >= self.legs_to_win
            if set_won:
                winner_side.sets_won += 1
                for s in self.sides:
                    s.legs_won = 0
                self.set_number += 1

            if set_won and winner_side.sets_won >= self.sets_to_win:
                messages.append(
                    {
                        "type": "match_completed",
                        "match_id": self.match_id,
                        "winner_side_index": side_idx,
                        "winner_player_id": visit_msg["player_id"],
                    }
                )
                self.match_active = False
                self.match_finished = True
                self.match_id = None
                self._clear_visit()
            else:
                next_start = (self.leg_start_pos + 1) % len(self.rotation)
                self._reset_leg(new_leg_number=self.leg_number + 1, leg_start_pos=next_start)
                messages.append({"type": "leg_started", "leg_number": self.leg_number})
        else:
            self._switch_turn()
            self._undo_point = undo_point

        messages.append(self.snapshot())
        return messages

    def commit_takeout(self) -> list[dict]:
        """Manually commit the current visit and advance the turn, without
        waiting for (or instead of) the board's own Takeout/reset events -
        needed when a dart was never detected at all, so the board never
        reaches those statuses on its own after the player fixes the darts
        by hand."""
        if self.match_finished:
            return []
        held = self._held_board_state if self.undo_active else None
        self._held_board_state = None
        messages = self._finalize_visit()
        # Undo (#43): was das Board waehrend der Korrektur gemeldet hat, gehoert schon zur naechsten
        # Aufnahme. Ein Reset (Throw/0) ist dabei harmlos: die neue Aufnahme ist noch nicht scharf.
        if held is not None and not self.match_finished:
            messages.extend(self._handle_state(held))
        return messages
