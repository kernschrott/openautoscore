import argparse
import asyncio
import http
import json
import logging
import math
import random
import sys
import threading
import urllib.error
import urllib.request

import websockets

# Rangfolge beim Ausbullen genau wie im Backend (Ring, dann Abstand, Gleichstand unter 3 mm)
from backend.game_logic import MAX_BULL_OUT_SIDES, rank_bull_out

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)
# "connection open"/"connection rejected" von websockets: Verbindungen loggt der Mock selbst ("Client verbunden"),
# und abgewiesene HTTP-Anfragen (Frontend fragt alle 3 s den Kalibrierstatus ab) wuerden das Terminal fuellen.
logging.getLogger("websockets").setLevel(logging.WARNING)

CLIENTS = set()
PORT = 3278
DEFAULT_API = "http://127.0.0.1:8000"

MULT_PREFIX = {"S": 1, "D": 2, "T": 3}
RANDOM_DARTS = [
    ("S1", 1), ("S5", 1), ("S17", 1), ("S20", 1),
    ("D8", 2), ("D16", 2), ("D20", 2),
    ("T19", 3), ("T20", 3), ("T5", 3),
    ("SB", 1), ("DB", 2), ("0", 0),
]


# Scheibengeometrie, normiert auf den Aussenrand des Doubles = 1.0 (wie die
# coords des echten Boards: x nach rechts, y nach OBEN, Mitte = 0/0).
BOARD_ORDER = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5]  # im Uhrzeigersinn ab oben
R_BULL, R_OUTER_BULL = 0.0374, 0.0935
R_TRIPLE = (0.582, 0.629)
R_DOUBLE = (0.953, 1.0)

# Streuung der Bot-Würfe (Standardabweichung in Scheibenradien; 1.0 = 170 mm):
# pro ~ 8 mm, club ~ 15 mm, anfaenger ~ 24 mm. Reihenfolge = Standard zuletzt.
SKILLS = {"pro": 0.05, "club": 0.09, "anfaenger": 0.14}
DEFAULT_SKILL = "club"
# Radius, auf den man beim Zielen in den jeweiligen Ring hält.
AIM_RADIUS = {1: (R_TRIPLE[1] + R_DOUBLE[0]) / 2, 2: (R_DOUBLE[0] + R_DOUBLE[1]) / 2, 3: sum(R_TRIPLE) / 2}


def make_throw(name: str, multiplier: int) -> dict:
    """Wurf-Objekt im Format des echten Boards: `segment` (inkl. bed/number)
    plus `coords` passend zum Segment, leicht gestreut."""
    if name in ("SB", "DB"):
        number, bed = 25, ("SingleBull" if name == "SB" else "DoubleBull")
        r = random.uniform(R_BULL, R_OUTER_BULL) if name == "SB" else random.uniform(0, R_BULL)
        theta = random.uniform(0, 2 * math.pi)
    elif multiplier == 0:
        number = random.choice(BOARD_ORDER)
        name, bed = f"M{number}", "Outside"
        r = random.uniform(1.03, 1.25)
        theta = math.radians(BOARD_ORDER.index(number) * 18 + random.uniform(-8, 8))
    else:
        number = int(name[1:])
        if multiplier == 3:
            bed, (lo, hi) = "Triple", R_TRIPLE
        elif multiplier == 2:
            bed, (lo, hi) = "Double", R_DOUBLE
        elif random.random() < 0.5:
            bed, (lo, hi) = "SingleInner", (R_OUTER_BULL, R_TRIPLE[0])
        else:
            bed, (lo, hi) = "SingleOuter", (R_TRIPLE[1], R_DOUBLE[0])
        margin = (hi - lo) * 0.15
        r = random.uniform(lo + margin, hi - margin)
        theta = math.radians(BOARD_ORDER.index(number) * 18 + random.uniform(-6, 6))
    return {
        "bouncer": False,
        "coords": {"x": r * math.sin(theta), "y": r * math.cos(theta)},
        "segment": {"bed": bed, "multiplier": multiplier, "name": name, "number": number},
    }


def segment_at(x: float, y: float) -> dict:
    """Segment-Objekt (`bed`, `multiplier`, `name`, `number`) für einen Punkt in
    Board-Koordinaten - Gegenstück zu `segmentAt` in frontend/src/utils/dartboard.ts."""
    r = math.hypot(x, y)
    angle = math.degrees(math.atan2(x, y)) % 360  # im Uhrzeigersinn ab oben
    number = BOARD_ORDER[int((angle + 9) // 18) % 20]
    if r > R_DOUBLE[1]:
        return {"bed": "Outside", "multiplier": 0, "name": f"M{number}", "number": number}
    if r <= R_BULL:
        return {"bed": "DoubleBull", "multiplier": 2, "name": "DB", "number": 25}
    if r <= R_OUTER_BULL:
        return {"bed": "SingleBull", "multiplier": 1, "name": "SB", "number": 25}
    if r >= R_DOUBLE[0]:
        return {"bed": "Double", "multiplier": 2, "name": f"D{number}", "number": number}
    if R_TRIPLE[0] <= r <= R_TRIPLE[1]:
        return {"bed": "Triple", "multiplier": 3, "name": f"T{number}", "number": number}
    bed = "SingleInner" if r < R_TRIPLE[0] else "SingleOuter"
    return {"bed": bed, "multiplier": 1, "name": f"S{number}", "number": number}


def aim_point(name: str, multiplier: int) -> tuple[float, float]:
    """Zielpunkt (Board-Koordinaten) für ein Feld: Mitte des Rings im Segment."""
    if name in ("SB", "DB"):
        return 0.0, 0.0  # Wer auf die 25 zielt, hält auf die Mitte
    theta = math.radians(BOARD_ORDER.index(int(name[1:])) * 18)
    r = AIM_RADIUS[multiplier]
    return r * math.sin(theta), r * math.cos(theta)


def throw_at(name: str, multiplier: int, sigma: float, rng=random) -> dict:
    """Wurf auf ein Zielfeld mit normalverteilter Streuung. Das getroffene Segment
    wird aus der Position abgeleitet, Name und `coords` passen also immer zusammen
    (ein Wurf auf T20 kann S20, S1, S5, T1, ... werden oder daneben gehen)."""
    if multiplier == 0:  # Fehlwurf: irgendwo knapp ausserhalb des Doubles
        theta = rng.uniform(0, 2 * math.pi)
        x0, y0 = 1.12 * math.sin(theta), 1.12 * math.cos(theta)
    else:
        x0, y0 = aim_point(name, multiplier)
    x, y = x0 + rng.gauss(0, sigma), y0 + rng.gauss(0, sigma)
    return {"bouncer": False, "coords": {"x": x, "y": y}, "segment": segment_at(x, y)}


class SimState:
    def __init__(self):
        self.throws = []
        self.sigma = SKILLS[DEFAULT_SKILL]
        self.delay = 0.8
        self.game_task = None
        self.api = DEFAULT_API
        self.bull_out = True

    def reset(self):
        self.throws = []


sim = SimState()


def parse_dart(token: str):
    """'t20' -> ('T20', 3), 's17' -> ('S17', 1), 'bull' -> ('SB', 1), 'dbull' -> ('DB', 2), 'miss' -> ('0', 0)"""
    t = token.strip().upper()
    if t in ("BULL", "OB", "B25", "25"):
        return "SB", 1
    if t in ("DBULL", "BULLSEYE", "DB", "B50", "50"):
        return "DB", 2
    if t in ("MISS", "0", "OUT"):
        return "0", 0
    if t and t[0] in MULT_PREFIX and t[1:].isdigit():
        return t, MULT_PREFIX[t[0]]
    if t.isdigit():
        return f"S{t}", 1
    raise ValueError(f"Unbekanntes Segment: {token!r}")


# --- x01-Spielsimulation ------------------------------------------------------
# Der Mock kennt kein Match - gezählt wird im Backend. Die Simulation führt aber
# eigene Scores (Double Out, Straight In wie das Backend-Default), damit die Bots
# sinnvoll zielen (Finish-Routen) und das Spiel wirklich zu Ende geht.

ALL_DARTS = (
    [(f"T{n}", 3) for n in range(20, 0, -1)]
    + [("DB", 2)]
    + [(f"D{n}", 2) for n in range(20, 0, -1)]
    + [("SB", 1)]
    + [(f"S{n}", 1) for n in range(20, 0, -1)]
)
# Bevorzugte Restwerte vor einem Double-Versuch (bester zuerst).
DOUBLE_PREF = [40, 32, 16, 24, 36, 20, 8, 12, 28, 4, 38, 34, 30, 26, 22, 18, 14, 10, 6, 2]
MAX_VISITS_PER_LEG = 150


def dart_value(name: str, multiplier: int) -> int:
    if name == "SB":
        return 25
    if name == "DB":
        return 50
    if multiplier == 0:
        return 0
    return int(name[1:]) * multiplier


def is_double(segment: dict) -> bool:
    return segment["multiplier"] == 2  # D1-D20 und DB


def finish_route(score: int, darts: int):
    """Kürzeste Route (letzter Dart ein Double) in höchstens `darts` Darts oder None."""
    for n in range(1, darts + 1):
        route = _route(score, n)
        if route:
            return route
    return None


def _route(score: int, n: int):
    if n == 1:
        for name, mult in ALL_DARTS:
            if mult == 2 and dart_value(name, mult) == score:
                return [(name, mult)]
        return None
    for name, mult in ALL_DARTS:  # hohe Felder zuerst
        rest = score - dart_value(name, mult)
        if rest < 2:
            continue
        tail = _route(rest, n - 1)
        if tail:
            return [(name, mult)] + tail
    return None


def aim_for(score: int, darts_left: int) -> tuple[str, int]:
    """Zielfeld des Bots: Finish-Route, sonst T20, sonst ein Single, das ein gutes Double hinterlässt."""
    route = finish_route(score, darts_left)
    if route:
        return route[0]
    if score >= 62:
        return "T20", 3
    best = None
    for single in range(20, 0, -1):
        leave = score - single
        if leave >= 2 and leave in DOUBLE_PREF:
            rank = DOUBLE_PREF.index(leave)
            if best is None or rank < best[0]:
                best = (rank, single)
    if best:
        return f"S{best[1]}", 1
    return f"S{max(1, min(20, score - 2))}", 1


def state_event(status: str, throws: list) -> dict:
    return {"type": "state", "data": {"status": status, "numThrows": len(throws), "throws": list(throws)}}


def bull_out_applies(players: int) -> bool:
    """Das Backend bullt nur bei 2 bis 3 Seiten aus (alle Darts in einer Aufnahme)."""
    return 1 < players <= MAX_BULL_OUT_SIDES


def play_bull_out(names: list[str], sigma: float, rng, order_out: list):
    """Ausbullen vor dem ersten Leg wie im Backend: jede Seite wirft einen Dart aufs
    Bull, alle in einer Aufnahme; Gleichstand (rank_bull_out) wirft neu, nur die
    Betroffenen. Liefert Events wie play_game und schreibt die Reihenfolge der
    Seiten nach `order_out`."""
    groups = [list(range(len(names)))]
    rnd = 0
    while any(len(g) > 1 for g in groups):
        gi = next(i for i, g in enumerate(groups) if len(g) > 1)
        queue = groups[gi]
        rnd += 1
        throws: list[dict] = []
        for side in queue:
            throw = throw_at("DB", 2, sigma, rng)
            throws.append(throw)
            dist = math.hypot(throw["coords"]["x"], throw["coords"]["y"]) * BOARD_RADIUS_MM
            note = f"Ausbullen (Runde {rnd}): {names[side]} {throw['segment']['name']} ({dist:.1f} mm)"
            yield state_event("Takeout" if len(throws) == 3 else "Throw", throws), 1.0, note
        yield state_event("Takeout in progress", throws), 1.2, None
        ranked = rank_bull_out(list(zip(queue, throws)))
        groups[gi : gi + 1] = ranked
        ties = [g for g in ranked if len(g) > 1]
        result = "Gleichstand " + ", ".join("/".join(names[s] for s in g) for g in ties) if ties else "entschieden"
        yield state_event("Throw", []), 0.6, f"-> Ausbullen {result}"
    order_out[:] = [g[0] for g in groups]
    log.info("Reihenfolge nach dem Ausbullen: %s", ", ".join(names[s] for s in order_out))


def play_game(start: int, names: list[str], legs: int, sigma: float, rng=random, bull_out: bool = False):
    """Erzeugt Schritt für Schritt die Board-Ereignisse eines kompletten x01-Matches
    (Double Out, `legs` Legs zum Sieg, Anwurf rotiert pro Leg wie im Backend).
    `bull_out`: vorher ausbullen (nur bei 2-3 Spielern, wie im Backend), das legt
    die Reihenfolge fest. Liefert `(event, pause, note)`; `pause` ist ein Faktor
    für `--delay`."""
    n = len(names)
    order = list(range(n))  # Wurfreihenfolge der Seiten (Index in names)
    if bull_out and bull_out_applies(n):
        yield from play_bull_out(names, sigma, rng, order)
    legs_won = [0] * n
    leg = 0
    while max(legs_won) < legs:
        scores = [start] * n
        starter = leg % n
        leg += 1
        won_by = None
        visit = -1
        while won_by is None:
            visit += 1
            if visit >= MAX_VISITS_PER_LEG:
                raise RuntimeError(f"Leg {leg} nach {MAX_VISITS_PER_LEG} Aufnahmen nicht beendet (Streuung zu gross?)")
            p = order[(starter + visit) % n]
            before = scores[p]
            running = before
            throws: list[dict] = []
            outcome = "open"
            for i in range(3):
                name, mult = aim_for(running, 3 - i)
                throw = throw_at(name, mult, sigma, rng)
                throws.append(throw)
                seg = throw["segment"]
                value = dart_value(seg["name"], seg["multiplier"])
                running -= value
                if running < 0 or running == 1 or (running == 0 and not is_double(seg)):
                    outcome = "bust"
                elif running == 0:
                    outcome = "checkout"
                note = f"{names[p]}: {seg['name']} (Rest {before if outcome == 'bust' else running})"
                yield state_event("Takeout" if len(throws) == 3 else "Throw", throws), 1.0, note
                if outcome != "open":
                    break
            yield state_event("Takeout in progress", throws), 1.2, None
            yield state_event("Throw", []), 0.6, f"-> naechster Spieler{' (BUST)' if outcome == 'bust' else ''}"
            if outcome == "checkout":
                scores[p] = 0
                won_by = p
            elif outcome != "bust":
                scores[p] = running
        legs_won[won_by] += 1
        log.info("Leg %d an %s (%s)", leg, names[won_by], ":".join(map(str, legs_won)))


def api_request(api: str, method: str, path: str, body: dict | None = None):
    req = urllib.request.Request(
        api.rstrip("/") + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.loads(res.read() or "null")
    except urllib.error.HTTPError as e:
        detail = json.loads(e.read() or "{}").get("detail", e.reason)
        raise RuntimeError(f"{method} {path}: {detail}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Backend unter {api} nicht erreichbar ({e.reason}) - laeuft uvicorn?") from e


def setup_match(api: str, names: list[str], start: int, legs: int, bull_out: bool) -> int:
    """Legt fehlende Spieler und das Match im Backend an und startet es."""
    existing = {p["name"].lower(): p["id"] for p in api_request(api, "GET", "/api/players?active=true")}
    ids = []
    for name in names:
        pid = existing.get(name.lower())
        if pid is None:
            pid = api_request(api, "POST", "/api/players", {"name": name})["id"]
        ids.append(pid)
    match = api_request(
        api,
        "POST",
        "/api/matches",
        {
            "mode": "x01",
            "sides": [{"player_ids": [pid]} for pid in ids],
            "x01_start_score": start,
            "x01_in": "straight",
            "x01_out": "double",
            "legs_to_win": legs,
            "sets_to_win": 1,
            "bull_out": bull_out,  # ausdruecklich: das Backend bullt sonst standardmaessig aus
        },
    )
    api_request(api, "POST", f"/api/matches/{match['id']}/start")
    return match["id"]


async def wait_for_backend(timeout: float = 30.0):
    if CLIENTS:
        return
    log.info("Warte auf die WebSocket-Verbindung des Backends (BOARD_WS_URL=ws://localhost:%s/api/v1/stream) ...", PORT)
    for _ in range(int(timeout * 5)):
        if CLIENTS:
            return
        await asyncio.sleep(0.2)
    raise RuntimeError("Backend hat sich nicht verbunden - zuerst uvicorn mit BOARD_WS_URL starten")


async def run_game(start: int, names: list[str], legs: int, api: str, setup: bool, bull_out: bool):
    try:
        await wait_for_backend()
        if setup:
            match_id = await asyncio.to_thread(setup_match, api, names, start, legs, bull_out)
            log.info(
                "Match %d gestartet: %d, %s, %d Leg(s) zum Sieg%s", match_id, start, " vs ".join(names), legs,
                ", mit Ausbullen" if bull_out and bull_out_applies(len(names)) else "",
            )
            await asyncio.sleep(1.0)
        else:
            log.info(
                "Ohne Setup: erwarte ein in der UI gestartetes Match (%d, %d Spieler, %s)", start, len(names),
                "mit Ausbullen" if bull_out and bull_out_applies(len(names)) else "ohne Ausbullen",
            )
        sim.reset()
        for event, pause, note in play_game(start, names, legs, sim.sigma, bull_out=bull_out):
            await broadcast(event)
            if note:
                log.info(note)
            await asyncio.sleep(sim.delay * pause)
        log.info("Spiel beendet")
    except asyncio.CancelledError:
        log.info("Spielsimulation abgebrochen")
        raise
    except RuntimeError as e:
        log.error("%s", e)
    finally:
        sim.game_task = None


def start_game(start: int, names: list[str], legs: int, api: str, setup: bool = True, bull_out: bool = True):
    if sim.game_task:
        raise ValueError("Es laeuft schon eine Spielsimulation - erst 'stop'")
    if not 1 <= len(names) <= 4:
        raise ValueError("1 bis 4 Spieler moeglich")
    if len({n.lower() for n in names}) != len(names):
        raise ValueError("Spielernamen muessen verschieden sein")
    if start < 2 or legs < 1:
        raise ValueError("Startscore >= 2 und mindestens 1 Leg")
    sim.game_task = asyncio.create_task(run_game(start, names, legs, api, setup, bull_out))


async def broadcast(event: dict):
    msg = json.dumps(event)
    if not CLIENTS:
        log.info("(kein Client verbunden) -> %s", event)
        return
    await asyncio.gather(*(c.send(msg) for c in list(CLIENTS)), return_exceptions=True)


async def throw_dart(name: str, multiplier: int, scatter: bool = False):
    sim.throws.append(throw_at(name, multiplier, sim.sigma) if scatter else make_throw(name, multiplier))
    n = len(sim.throws)
    status = "Takeout" if n == 3 else "Throw"
    event = {"type": "state", "data": {"status": status, "numThrows": n, "throws": sim.throws}}
    await broadcast(event)
    log.info("gesendet: status=%s numThrows=%d segment=%s x%d", status, n, name, multiplier)


BOARD_RADIUS_MM = 170.0  # coords 1,0 = Aussenrand des Doubles


def move_throw(throw: dict, dx_mm: float, dy_mm: float) -> dict:
    """Wurf um dx/dy (mm, y nach oben) verschoben; das Segment folgt der neuen Position."""
    x = throw["coords"]["x"] + dx_mm / BOARD_RADIUS_MM
    y = throw["coords"]["y"] + dy_mm / BOARD_RADIUS_MM
    return {**throw, "coords": {"x": x, "y": y}, "segment": segment_at(x, y)}


async def move_last(dx_mm: float, dy_mm: float):
    """Wie der echte Dienst, wenn eine weitere Kamera die Position verbessert: gleiches
    numThrows, ganze Liste, `event: "Dart corrected"`."""
    if not sim.throws:
        raise ValueError("Kein Dart in der Aufnahme - erst werfen")
    before = sim.throws[-1]
    sim.throws[-1] = after = move_throw(before, dx_mm, dy_mm)
    n = len(sim.throws)
    event = state_event("Takeout" if n == 3 else "Throw", sim.throws)
    event["data"]["event"] = "Dart corrected"
    await broadcast(event)
    dist = math.hypot(after["coords"]["x"], after["coords"]["y"]) * BOARD_RADIUS_MM
    log.info(
        "gesendet: Dart corrected, Dart %d %s -> %s (%.1f mm von der Mitte)",
        n, before["segment"]["name"], after["segment"]["name"], dist,
    )


async def takeout_in_progress():
    event = {
        "type": "state",
        "data": {"status": "Takeout in progress", "numThrows": len(sim.throws), "throws": sim.throws},
    }
    await broadcast(event)
    log.info("gesendet: status=Takeout in progress")


async def next_turn(event_name: str | None = None):
    sim.reset()
    event = {"type": "state", "data": {"status": "Throw", "numThrows": 0, "throws": []}}
    if event_name:
        event["data"]["event"] = event_name
    await broadcast(event)
    log.info("gesendet: status=Throw numThrows=0 (%s)", event_name or "naechster Spieler")


async def process_request(connection, request):
    """HTTP neben dem WebSocket auf demselben Port, wie beim echten Dienst: `POST /api/v1/board/reset`
    (Reset-Button im Frontend) und `GET /api/v1/health`. Alles andere, z.B. Kalibrierstatus und
    Debug-Modus, kennt der Mock nicht (404, das Frontend zeigt dann einfach keinen Hinweis).
    websockets nennt die HTTP-Methode nicht, /api/v1/board/reset setzt also bei jeder Methode zurueck."""
    if "upgrade" in request.headers.get("Connection", "").lower():
        return None  # WebSocket-Verbindung (/api/v1/stream): normal weiter
    path = request.path.split("?", 1)[0]
    if path == "/api/v1/board/reset":
        if sim.game_task:
            log.warning("Reset abgelehnt: Spielsimulation laeuft (erst 'stop')")
            return connection.respond(http.HTTPStatus.CONFLICT, "Spielsimulation laeuft\n")
        await next_turn("Manual reset")
        return connection.respond(http.HTTPStatus.OK, "ok\n")
    if path == "/api/v1/health":
        return connection.respond(http.HTTPStatus.OK, "pong\n")
    return connection.respond(http.HTTPStatus.NOT_FOUND, "Im Mock nicht vorhanden\n")


async def motion(darts: int):
    event = {"type": "motion_state", "data": {"darts": darts}}
    await broadcast(event)
    log.info("gesendet: motion_state darts=%d", darts)


async def send_ignored():
    event = {"type": "stats", "data": {"fps": 30}}
    await broadcast(event)
    log.info("gesendet: stats (sollte vom Listener ignoriert werden)")


async def auto_turn():
    await next_turn()
    for _ in range(3):
        await asyncio.sleep(0.8)
        name, mult = random.choice(RANDOM_DARTS)
        if len(sim.throws) < 3:
            await throw_dart(name, mult, scatter=True)
    await asyncio.sleep(1.0)
    await takeout_in_progress()
    await asyncio.sleep(1.0)
    await next_turn()


def print_help():
    print(
        """
Befehle:
  <segment>       Wurf simulieren, z.B. "s17", "d16", "t20", "bull", "dbull", "miss"
  move <dx> [dy]  letzten Dart um dx/dy mm verschieben (y nach oben) und als 'Dart corrected' neu senden,
                  z.B. "move 0 -3" (3 mm nach unten); beim Bull aendert das den Abstand zur Mitte
  takeout | to    'Takeout in progress' senden
  reset  | next   Turn zuruecksetzen (naechster Spieler, numThrows=0)
  motion <n>      motion_state Event mit darts=n senden
  stats           cam_stats/stats Event senden (wird vom Listener ignoriert)
  auto [n]        n komplette Aufnahmen automatisch simulieren (3 Wuerfe + Takeout + Reset), Standard 1
  game [score] [spieler] [legs]
                  komplettes x01-Spiel (Double Out) simulieren, Standard 501 2 1: legt Spieler und
                  Match im Backend an, startet es und spielt bis zum Sieg (z.B. "game 301 4 2");
                  bei 2-3 Spielern zuerst Ausbullen (aus mit --no-bull-out beim Start)
  stop            laufende Spielsimulation abbrechen
  skill [name]    Streuung der Bot-Wuerfe: pro | club | anfaenger (ohne Name: aktuellen Wert zeigen)
  help            diese Hilfe anzeigen
  quit | exit     Server beenden
"""
    )


async def handler(websocket):
    CLIENTS.add(websocket)
    peer = websocket.remote_address
    log.info("Client verbunden: %s (aktive Clients: %d)", peer, len(CLIENTS))
    try:
        async for _ in websocket:
            pass
    finally:
        CLIENTS.discard(websocket)
        log.info("Client getrennt: %s (aktive Clients: %d)", peer, len(CLIENTS))


def stdin_reader(loop: asyncio.AbstractEventLoop, queue: asyncio.Queue):
    for line in sys.stdin:
        asyncio.run_coroutine_threadsafe(queue.put(line.strip()), loop)


async def command_loop(queue: asyncio.Queue, stop_event: asyncio.Event):
    while True:
        line = await queue.get()
        if not line:
            continue
        parts = line.split()
        cmd = parts[0].lower()
        try:
            if cmd in ("q", "quit", "exit"):
                log.info("Beende Server ...")
                stop_event.set()
                return
            elif cmd in ("takeout", "to"):
                await takeout_in_progress()
            elif cmd in ("reset", "next", "n"):
                await next_turn()
            elif cmd in ("motion", "m"):
                d = int(parts[1]) if len(parts) > 1 else 3
                await motion(d)
            elif cmd in ("move", "mv"):
                if sim.game_task:
                    log.warning("Spielsimulation laeuft - 'move' erst nach 'stop'")
                    continue
                if len(parts) < 2:
                    raise ValueError("move <dx_mm> [dy_mm]")
                await move_last(float(parts[1]), float(parts[2]) if len(parts) > 2 else 0.0)
            elif cmd in ("stats", "cam"):
                await send_ignored()
            elif cmd in ("auto", "a"):
                count = int(parts[1]) if len(parts) > 1 else 1
                if count < 1:
                    raise ValueError("Anzahl muss mindestens 1 sein")
                for i in range(count):
                    if count > 1:
                        log.info("Auto-Turn %d/%d", i + 1, count)
                    await auto_turn()
                    if i < count - 1:
                        await asyncio.sleep(1.5)
            elif cmd in ("game", "g"):
                nums = [int(x) for x in parts[1:4]]
                start, players, legs = (nums + [501, 2, 1][len(nums):])[:3]
                start_game(start, [f"Mock {i + 1}" for i in range(players)], legs, sim.api, bull_out=sim.bull_out)
            elif cmd == "stop":
                if sim.game_task:
                    sim.game_task.cancel()
                else:
                    log.info("Keine Spielsimulation aktiv")
            elif cmd == "skill":
                if len(parts) > 1:
                    if parts[1].lower() not in SKILLS:
                        raise ValueError(f"Unbekanntes Level, moeglich: {', '.join(SKILLS)}")
                    sim.sigma = SKILLS[parts[1].lower()]
                name = next((k for k, v in SKILLS.items() if v == sim.sigma), "frei")
                log.info("Streuung: %s (sigma %.3f)", name, sim.sigma)
            elif cmd in ("help", "h", "?"):
                print_help()
            else:
                if sim.game_task:
                    log.warning("Spielsimulation laeuft - manuelle Wuerfe erst nach 'stop'")
                    continue
                if len(sim.throws) >= 3:
                    log.warning("Bereits 3 Wuerfe erfasst - erst 'takeout' und dann 'reset' senden")
                    continue
                name, mult = parse_dart(line)
                await throw_dart(name, mult)
        except ValueError as e:
            log.warning(str(e))


async def main():
    parser = argparse.ArgumentParser(description="Mock Board WebSocket Server zum Testen von listener.py")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=3278)
    parser.add_argument("--demo", action="store_true", help="fortlaufend automatische Turns simulieren, ohne Tastatureingabe")
    parser.add_argument("--game", type=int, metavar="SCORE", help="x01-Spiel (z.B. 301 oder 501, Double Out) simulieren, sobald das Backend verbunden ist")
    parser.add_argument("--players", type=int, default=2, help="Spielerzahl fuer --game (1-4, Standard 2)")
    parser.add_argument("--names", help="Spielernamen fuer --game, kommagetrennt (Standard: Mock 1, Mock 2, ...)")
    parser.add_argument("--legs", type=int, default=1, help="Legs zum Sieg fuer --game (Standard 1)")
    parser.add_argument("--skill", choices=list(SKILLS), default=DEFAULT_SKILL, help="Streuung der Bot-Wuerfe (Standard club)")
    parser.add_argument("--delay", type=float, default=0.8, help="Sekunden zwischen zwei Darts in der Simulation (Standard 0.8)")
    parser.add_argument("--api", default=DEFAULT_API, help=f"Backend-URL fuer das Match-Setup bei --game (Standard {DEFAULT_API})")
    parser.add_argument("--no-setup", action="store_true", help="bei --game kein Match anlegen: das Match wurde bereits in der UI gestartet")
    parser.add_argument("--no-bull-out", action="store_true", help="ohne Ausbullen spielen (Standard: Ausbullen bei 2-3 Spielern, wie im Backend)")
    args = parser.parse_args()
    global PORT
    PORT = args.port
    sim.sigma = SKILLS[args.skill]
    sim.delay = args.delay
    sim.api = args.api
    sim.bull_out = not args.no_bull_out
    names = [n.strip() for n in args.names.split(",") if n.strip()] if args.names else [f"Mock {i + 1}" for i in range(args.players)]

    stop_event = asyncio.Event()
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    async with websockets.serve(handler, args.host, args.port, process_request=process_request):
        log.info("Mock-Server laeuft auf ws://%s:%d/api/v1/stream", args.host, args.port)
        log.info("Listener damit verbinden, z.B.: BOARD_WS_URL=ws://localhost:%d/api/v1/stream python3 listener.py", args.port)

        if args.game:
            try:
                start_game(args.game, names, args.legs, args.api, setup=not args.no_setup, bull_out=sim.bull_out)
            except ValueError as e:
                parser.error(str(e))

        if args.demo:
            log.info("Demo-Modus: simuliere fortlaufend Turns (Strg+C zum Beenden)")
            while True:
                await auto_turn()
                await asyncio.sleep(1.5)
        else:
            print_help()
            threading.Thread(target=stdin_reader, args=(loop, queue), daemon=True).start()
            await command_loop(queue, stop_event)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
