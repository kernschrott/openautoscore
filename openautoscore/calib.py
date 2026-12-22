"""Kamerakalibrierung: Bild -> Boardebene (mm, Bull = 0/0, y nach oben negativ)."""
import itertools
import math

import cv2
import numpy as np

ORDER = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5]  # im Uhrzeigersinn ab oben
WHITES = [1, 4, 6, 15, 17, 19, 16, 11, 9, 5]  # weisse Segmente = gruene Doppel/Triple-Bloecke
R_TRIPLE, R_DOUBLE, R_LABEL = 103.0, 166.0, 185.0
# Ringgrenzen in mm (Normmasse). Nach der Kalibrierung durch die am echten Board gemessenen Werte ersetzt
# (config.calibrate_all -> measure_board); das Unicorn Eclipse am Dart-PC weicht rund 1 mm ab.
NOMINAL = {"bull_in": 6.35, "bull_out": 15.9, "triple_in": 99.0, "triple_out": 107.0, "double_in": 162.0,
           "double_out": 170.0}
BOARD = dict(NOMINAL)
# Pruefschwellen der Kalibrierung (gemessen an den Dev-Kameras: Radienfehler der Block-Schwerpunkte 1,6-1,8 mm,
# Abstand der zweitbesten Drehung mindestens 2,3x so gross wie der der besten).
MAX_BLOCK_ERR_MM = 4.0   # groesster Radienfehler der 21 Block-Schwerpunkte nach der Homographie
MIN_ROT_RATIO = 1.5      # zweitbeste / beste Drehung (Abstand der projizierten '20' zum Klick)
MAX_RING_SHIFT_MM = 3.0  # gemessene Ringgrenze darf so weit von den Normmassen abweichen
# Drehung ohne Klick auf die 20 (Ziffernbreiten, siehe _numeral_widths); an drei Kameras mit Winmau Blade 6:
# beste Korrelation 0,80-0,86, naechste mindestens 0,14 darunter.
MIN_NUMERAL_CORR = 0.5
MIN_NUMERAL_GAP = 0.1
NUMERAL_R = (202.0, 222.0)  # mm, Nummernring ausserhalb des Doubles


def _green_blobs(img, min_area=150, min_sat=110):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    green = ((hsv[..., 0] > 45) & (hsv[..., 0] < 90) & (hsv[..., 1] > min_sat) & (hsv[..., 2] > 80)).astype(np.uint8)
    n, _, st, cen = cv2.connectedComponentsWithStats(green)
    return [cen[i] for i in range(1, n) if st[i, 4] > min_area]


def _adaptive_sat(img):
    """Saettigungsschwelle aus dem Bild: im Gruen-Fenster trennen sich Hintergrund (niedrige S) und Bloecke (hohe S)
    meist klar; Otsu liefert die Trennstelle, die Haelfte davon laesst auch blasse Bloecke (wenig Licht) zu."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    sel = (hsv[..., 0] > 45) & (hsv[..., 0] < 90) & (hsv[..., 2] > 80)
    if sel.sum() < 2000:
        return None
    t, _ = cv2.threshold(hsv[..., 1][sel].reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return float(t)


def _stages(img):
    """Blobmengen in der Reihenfolge, in der sie probiert werden: erst die festen Stufen (streng -> locker, wie
    bisher), danach Stufen mit bildabhaengiger Saettigung. Liefert (Beschreibung, Blobs)."""
    for s, a in ((s, a) for s in (110, 90, 70) for a in (150, 100, 60)):
        yield f"S>{s}, Flaeche>{a}", _green_blobs(img, a, s)
    t = _adaptive_sat(img)
    if t is not None:
        for f in (0.5, 0.35):
            s = min(max(t * f, 25.0), 110.0)
            yield f"adaptiv S>{s:.0f}, Flaeche>40", _green_blobs(img, 40, s)


def _groups(comps):
    """Bull + 10 (Triple, Doppel)-Paare im Uhrzeigersinn (Bildorientierung)."""
    mid = np.mean(comps, 0)
    bull = min(comps, key=lambda p: np.linalg.norm(p - mid))
    pts = [p for p in comps if np.linalg.norm(p - bull) > 40]
    if len(pts) != 20:
        raise ValueError(f"erwartet 20 gruene Bloecke, gefunden {len(pts)}")

    def ang(p):
        return math.atan2(p[0] - bull[0], -(p[1] - bull[1]))

    pts.sort(key=ang)
    best = None
    for off in (0, 1):
        pairs, cost = [], 0.0
        for k in range(10):
            a, b = pts[(2 * k + off) % 20], pts[(2 * k + 1 + off) % 20]
            cost += abs((ang(a) - ang(b) + math.pi) % (2 * math.pi) - math.pi)
            pairs.append((a, b) if np.linalg.norm(a - bull) < np.linalg.norm(b - bull) else (b, a))
        if best is None or cost < best[0]:
            best = (cost, pairs)
    return bull, best[1]


def _homography(bull, groups, ai):
    src, dst = [(0.0, 0.0)], [tuple(bull)]
    for k in range(10):
        num = WHITES[(9 + (k - ai)) % 10]  # Gruppe ai ist Segment 5 (Index 9 in WHITES)
        th = math.radians(18 * ORDER.index(num))
        for pt, r in ((groups[k][0], R_TRIPLE), (groups[k][1], R_DOUBLE)):
            src.append((r * math.sin(th), -r * math.cos(th)))
            dst.append(tuple(pt))
    H, _ = cv2.findHomography(np.float32(dst), np.float32(src), cv2.RANSAC, 6.0)
    return H


def _block_error(bull, groups, H):
    """Groesster Radienfehler (mm) der Block-Schwerpunkte nach H: Bull soll bei 0, Triple bei 103, Doppel bei 166 mm
    liegen. Ein falscher Block in der Menge (Spiegelung, Fremdfleck) oder eine falsche Zuordnung zeigt sich hier."""
    pts = [tuple(bull)] + [tuple(p) for g in groups for p in g]
    rad = np.linalg.norm(cv2.perspectiveTransform(np.float32([pts]), H)[0], axis=1)
    return float(np.abs(rad - np.array([0.0] + [R_TRIPLE, R_DOUBLE] * 10)).max())


# Kanten der farbigen Ringe und auf welcher Seite der Ring liegt (+1 aussen, -1 innen)
RING_EDGES = (("triple_in", +1), ("triple_out", -1), ("double_in", +1), ("double_out", -1))


def ring_edges(img, H, board=None, step_deg=1.0):
    """Echte Ringkanten im Leerbild entlang radialer Linien suchen (Farbwechsel farbiger Ring <-> schwarz/weiss).
    Liefert Paare (Bildpunkt, Sollpunkt mm), die Abweichungen in mm (gemessen - soll) und je Paar den Kantennamen.
    board: Sollradien (Standard: BOARD)."""
    board = board or BOARD
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    col = cv2.GaussianBlur(hsv[..., 1] * (hsv[..., 2] > 60), (3, 3), 0)
    Hi = np.linalg.inv(H)
    rs = np.arange(-6, 6.01, 0.25)
    pairs, errs, names = [], [], []
    for th in np.arange(0, 360, step_deg):
        if min((th - 9) % 18, 18 - (th - 9) % 18) < 2.5:  # Draehte zwischen den Segmenten meiden
            continue
        u = np.array([math.sin(math.radians(th)), -math.cos(math.radians(th))])
        for edge, sgn in RING_EDGES:
            R = board[edge]
            px = cv2.perspectiveTransform(np.float32([[(R + r) * u for r in rs]]), Hi)[0]
            vals = cv2.remap(col, px[:, 0].reshape(1, -1), px[:, 1].reshape(1, -1), cv2.INTER_LINEAR)[0]
            ring, other = vals[rs * sgn > 2].mean(), vals[rs * sgn < -2].mean()
            if ring - other < 40:  # zu wenig Kontrast (Spiegelung)
                continue
            s = (vals - (ring + other) / 2) * sgn  # steigt an der Kante nach aussen
            idx = np.nonzero((s[:-1] <= 0) & (s[1:] > 0))[0]
            if len(idx) != 1:
                continue
            i = idx[0]
            r0 = rs[i] + (rs[i + 1] - rs[i]) * (-s[i]) / (s[i + 1] - s[i])
            pairs.append((cv2.perspectiveTransform(np.float32([[(R + r0) * u]]), Hi)[0, 0], R * u))
            errs.append(r0)
            names.append(edge)
    return pairs, np.array(errs), names


def measure_board(images, homographies):
    """Ringgrenzen des echten Boards: je Kante der Median der Abweichung ueber alle Kameras (Kamerafehler mitteln sich
    heraus, die Abweichung des Boards von den Normmassen nicht)."""
    offs = {}
    for c, img in images.items():
        _, errs, names = ring_edges(img, homographies[c], NOMINAL)
        for e, n in zip(errs, names):
            offs.setdefault(n, []).append(e)
    board = dict(NOMINAL)
    for n, v in offs.items():
        if len(v) >= 100:
            board[n] = NOMINAL[n] + float(np.clip(np.median(v), -MAX_RING_SHIFT_MM, MAX_RING_SHIFT_MM))
    return board


def refine(img, H, rounds=3, info=None):
    """Homographie an die echten Ringkanten (Radien aus BOARD) anpassen; genauer als die 20 Blockschwerpunkte.
    info (dict) bekommt "refined": False, wenn es nicht gelang (zu wenige Kantenpaare, keine Homographie)."""
    if info is not None:
        info["refined"] = True
    for _ in range(rounds):
        pairs, _, _ = ring_edges(img, H)
        if len(pairs) < 200:
            if info is not None:
                info["refined"] = False
            return H
        Hn, _ = cv2.findHomography(np.float32([p for p, _ in pairs]), np.float32([q for _, q in pairs]),
                                   cv2.RANSAC, 1.5)
        if Hn is None:
            if info is not None:
                info["refined"] = False
            return H
        H = Hn
    return H


def _numeral_widths(gray, H, ppm=3, half=15.0):
    """Breite der Ziffern im Nummernring je Segment (mm, ab oben im Uhrzeigersinn) fuer die Drehung, die H annimmt.
    Segmentmuster wiederholen sich alle 36 Grad; ein- und zweistellige Zahlen (20, 1, 18, 4, 13, ...) tun das nicht.
    Je Segment wird der Ring entzerrt und die Ausdehnung der hellen Pixel quer zum Radius gemessen."""
    Hi = np.linalg.inv(H)
    us = np.arange(-half, half, 1 / ppm)
    vs = np.arange(NUMERAL_R[0], NUMERAL_R[1], 1 / ppm)
    U, V = np.meshgrid(us, vs)
    out = []
    for j in range(20):
        th = math.radians(18 * j)
        X, Y = U * math.cos(th) + V * math.sin(th), U * math.sin(th) - V * math.cos(th)
        pts = np.stack([X.ravel(), Y.ravel()], 1).astype(np.float32)[None]
        ip = cv2.perspectiveTransform(pts, Hi)[0].reshape(U.shape + (2,))
        t = cv2.remap(gray, ip[..., 0].astype(np.float32), ip[..., 1].astype(np.float32), cv2.INTER_LINEAR).astype(float)
        mid = np.percentile(t, 50)
        cols = np.nonzero((t > mid + 0.5 * (t.max() - mid)).sum(0) >= 3)[0]
        out.append((cols.max() - cols.min()) / ppm if len(cols) else 0.0)
    return np.minimum(out, 28.0)  # Logos und Schrauben neben der Zahl nicht zaehlen lassen


_DIGITS = np.array([len(str(n)) for n in ORDER], float)


def numeral_fit(gray, H):
    """Korrelation der gemessenen Ziffernbreiten mit der Stellenzahl der Zahlen, die H annimmt (1 = perfekt)."""
    w = _numeral_widths(gray, H)
    return float(np.corrcoef(_DIGITS, w)[0, 1]) if w.std() > 0 else -1.0


def _fit(blobs, label20_xy, img=None):
    """Homographie aus einer Blobmenge. Liefert (H, Blockfehler mm, Drehungsverhaeltnis) oder wirft ValueError.
    label20_xy None: Drehung aus den Ziffern im Nummernring (img noetig); als Verhaeltnis dient dann 2,0, wenn die
    beste Drehung klar vorn liegt, sonst 1,0 (wird abgelehnt)."""
    bull, groups = _groups(blobs)
    if label20_xy is None:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        fits = []
        for ai in range(10):
            H = _homography(bull, groups, ai)
            if H is None:
                raise ValueError("keine Homographie")
            fits.append((numeral_fit(gray, H), H))
        fits.sort(key=lambda f: -f[0])
        (c0, H), (c1, _) = fits[0], fits[1]
        ok = c0 >= MIN_NUMERAL_CORR and c0 - c1 >= MIN_NUMERAL_GAP
        return H, _block_error(bull, groups, H), 2.0 if ok else 1.0
    p20 = np.float32([[label20_xy]])
    fits = []
    for ai in range(10):
        H = _homography(bull, groups, ai)
        if H is None:
            raise ValueError("keine Homographie")
        proj = cv2.perspectiveTransform(np.float32([[[0.0, -R_LABEL]]]), np.linalg.inv(H))[0, 0]
        fits.append((float(np.linalg.norm(proj - p20[0, 0])), H))
    fits.sort(key=lambda f: f[0])
    (e0, H), (e1, _) = fits[0], fits[1]
    return H, _block_error(bull, groups, H), e1 / max(e0, 1.0)


class RotationUnknown(ValueError):
    """Gruene Bloecke stimmig, aber die Drehung war ohne Klick auf die 20 nicht eindeutig (z.B. Board mit anderem
    Nummernring). Ein Klick auf die 20 loest das."""


def calibrate(empty_img, label20_xy=None, refined=False, info=None):
    """H (Bild->mm) aus leerem Referenzbild. label20_xy: ungefaehre Bildposition der aufgedruckten '20'
    (legt die Drehung fest, da die Segmentmuster sich alle 36 Grad wiederholen). Ohne Angabe (None) wird die Drehung
    automatisch aus den Ziffern im Nummernring bestimmt. refined=True: zusaetzlich an die
    Ringkanten in BOARD angepasst (vorher measure_board, siehe config.calibrate_all).
    Gruene Bloecke: erst feste Stufen (streng -> locker, dann bildabhaengige Saettigung). Eine Stufe gilt nur, wenn
    ihre Bloecke eine stimmige Homographie ergeben (Radienfehler, eindeutige Drehung); bei 22-23 Blobs wird der
    Fremdfleck gesucht. Sonst ValueError mit dem Ergebnis jeder Stufe. info (dict) bekommt Stufe und Kennzahlen."""
    tried, best, rot_only = [], None, False
    for desc, blobs in _stages(empty_img):
        n = len(blobs)
        if not 21 <= n <= 23:
            tried.append(f"{desc}: {n} Bloecke")
            continue
        for sub in itertools.combinations(range(n), 21):
            try:
                H, err, ratio = _fit([blobs[i] for i in sub], label20_xy, empty_img)
            except ValueError:
                continue
            if err <= MAX_BLOCK_ERR_MM and ratio < MIN_ROT_RATIO:
                rot_only = True  # Bloecke passen, nur die Drehung ist offen
            if err <= MAX_BLOCK_ERR_MM and ratio >= MIN_ROT_RATIO and (best is None or err < best[1]):
                best = (H, err, ratio, desc)
        if best:
            break
        tried.append(f"{desc}: {n} Bloecke, aber keine stimmige Homographie")
    if best is None and rot_only and label20_xy is None:
        raise RotationUnknown("Drehung nicht automatisch erkannt: auf die aufgedruckte 20 klicken")
    if best is None:
        raise ValueError("Kalibrierung fehlgeschlagen, gruene Bloecke: " + "; ".join(tried[-4:])
                         + " (erwartet 21 = Bull + 20; Licht, Referenzbild und Klick auf die 20 pruefen)")
    H, err, ratio, desc = best
    if info is not None:
        info.update(stage=desc, block_err_mm=err, rot_ratio=ratio)
    return refine(empty_img, H, info=info) if refined else H


def to_board(H, xy):
    return cv2.perspectiveTransform(np.float32([[xy]]), H)[0, 0]


def score(p):
    """Board-Punkt (mm) -> Bezeichnung wie 'T20', 'S5', 'D-Bull', 'MISS'."""
    r = math.hypot(*p)
    th = math.degrees(math.atan2(p[0], -p[1])) % 360
    seg = ORDER[int(((th + 9) % 360) // 18)]
    b = BOARD
    if r < b["bull_in"]:
        return "D-Bull"
    if r < b["bull_out"]:
        return "Bull"
    if r > b["double_out"]:
        return "MISS"
    if b["triple_in"] <= r <= b["triple_out"]:
        return f"T{seg}"
    if b["double_in"] <= r <= b["double_out"]:
        return f"D{seg}"
    return f"S{seg}"


R_BOARD = 170.0  # mm, = 1.0 in coords (Aussenrand des Doubles nach Norm; bleibt fest, damit coords vergleichbar sind)


def segment_info(p):
    """Board-Punkt (mm, y nach unten positiv wie im Bild) -> (coords, segment) im Format des Vertrags
    (poc_backend.md 3.5): coords normiert auf den Doublerand, y zeigt nach oben."""
    r = math.hypot(*p)
    th = math.degrees(math.atan2(p[0], -p[1])) % 360
    num = ORDER[int(((th + 9) % 360) // 18)]
    coords = {"x": round(float(p[0]) / R_BOARD, 4), "y": round(-float(p[1]) / R_BOARD, 4)}
    b = BOARD
    if r < b["bull_in"]:
        seg = {"bed": "DoubleBull", "multiplier": 2, "name": "DB", "number": 25}
    elif r < b["bull_out"]:
        seg = {"bed": "SingleBull", "multiplier": 1, "name": "SB", "number": 25}
    elif r > b["double_out"]:
        seg = {"bed": "Outside", "multiplier": 0, "name": f"M{num}", "number": num}
    elif b["triple_in"] <= r <= b["triple_out"]:
        seg = {"bed": "Triple", "multiplier": 3, "name": f"T{num}", "number": num}
    elif b["double_in"] <= r <= b["double_out"]:
        seg = {"bed": "Double", "multiplier": 2, "name": f"D{num}", "number": num}
    else:
        seg = {"bed": "SingleInner" if r < b["triple_in"] else "SingleOuter", "multiplier": 1, "name": f"S{num}",
               "number": num}
    return coords, seg


def draw_overlay(img, H):
    """Ringe und Segmentnummern der Kalibrierung ins Bild zeichnen (zur Sichtpruefung)."""
    out = img.copy()
    Hi = np.linalg.inv(H)

    def px(x, y):
        return cv2.perspectiveTransform(np.float32([[[x, y]]]), Hi)[0, 0]

    for r in BOARD.values():
        poly = [px(r * math.sin(a), -r * math.cos(a)) for a in np.linspace(0, 2 * math.pi, 120)]
        cv2.polylines(out, [np.int32(poly)], True, (255, 0, 255), 1)
    for i, num in enumerate(ORDER):
        th = math.radians(18 * i)
        p = px(135 * math.sin(th), -135 * math.cos(th))
        cv2.putText(out, str(num), (int(p[0]) - 10, int(p[1]) + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
    return out


def draw_blobs(img, label20=None):
    """Diagnosebild fuer die Blockerkennung: gefundene gruene Bloecke (nummeriert), Anzahl und Stufe, dazu der Klick auf
    die '20' (cyan). Nimmt die erste Stufe mit 21-23 Bloecken, sonst die mit der naechsten Anzahl (zeigt, was fehlt)."""
    out = img.copy()
    stages = list(_stages(img))
    desc, blobs = next(((d, b) for d, b in stages if 21 <= len(b) <= 23), None) or min(
        stages, key=lambda st: abs(len(st[1]) - 21))
    for i, p in enumerate(blobs):
        c = (int(p[0]), int(p[1]))
        cv2.circle(out, c, 9, (0, 0, 255), 2)
        cv2.putText(out, str(i + 1), (c[0] + 10, c[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2)
    if label20 is not None:
        c = (int(label20[0]), int(label20[1]))
        cv2.drawMarker(out, c, (255, 255, 0), cv2.MARKER_CROSS, 30, 2)
        cv2.putText(out, "20", (c[0] + 16, c[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)
    cv2.putText(out, f"{len(blobs)} Bloecke (erwartet 21), {desc}", (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                (0, 255, 0) if len(blobs) == 21 else (0, 0, 255), 2)
    return out
