"""Dartspitzen pro Kamera (Hintergrund-Differenz) und Fusion in der Boardebene."""
import cv2
import numpy as np

from .calib import to_board


def _gray(img):
    return cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0)


def tips_px(frame, empty, thresh=35, min_area=150, min_prom=8):
    """Bildpositionen der Dartspitzen: prominente untere Spitzen der Differenzmaske."""
    return tips_from_diff(cv2.absdiff(_gray(frame), _gray(empty)) > thresh, min_area, min_prom)


def tips_from_diff(diff, min_area=150, min_prom=8):
    mask = cv2.morphologyEx(diff.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask)
    tips = []
    for i in range(1, n):
        if st[i, 4] < min_area:
            continue
        x0, y0, w, h = st[i, :4]
        comp = lab[y0:y0 + h, x0:x0 + w] == i
        # unterste Pixelzeile je Spalte
        bottom = np.where(comp.any(0), h - 1 - np.argmax(comp[::-1], axis=0), -1).astype(float)
        bottom = np.convolve(bottom, np.ones(3) / 3, mode="same")
        for x in range(1, w - 1):
            if bottom[x] < 0 or bottom[x] < bottom[x - 1] or bottom[x] < bottom[x + 1]:
                continue
            lo = max(0, x - 15)
            hi = min(w, x + 16)
            # Prominenz: Spitze muss ueber dem Umfeld hervorstehen
            if bottom[x] - min(bottom[lo:hi][bottom[lo:hi] >= 0]) >= min_prom and bottom[x] == bottom[lo:hi].max():
                tips.append((x0 + x, y0 + bottom[x]))
    return tips


def dedupe(points, radius=12.0):
    """Mehrfachspitzen desselben Darts innerhalb einer Kamera zusammenfassen."""
    out = []
    for p in points:
        for cl in out:
            if np.linalg.norm(np.mean(cl, 0) - p) < radius:
                cl.append(p)
                break
        else:
            out.append([p])
    return [np.mean(cl, 0) for cl in out]


def fuse(per_cam, radius=25.0):
    """per_cam: {cam: [Boardpunkte mm]} -> Liste (Punkt, Anzahl Kameras), staerkste zuerst."""
    per_cam = {cam: dedupe(ps) for cam, ps in per_cam.items()}
    pts = [(np.asarray(p, float), cam) for cam, ps in per_cam.items() for p in ps]
    clusters = []
    for p, cam in pts:
        for cl in clusters:
            if cam not in cl["cams"] and np.linalg.norm(cl["mean"] - p) < radius:
                cl["pts"].append(p)
                cl["cams"].add(cam)
                cl["mean"] = np.median(cl["pts"], 0)
                break
        else:
            clusters.append({"pts": [p], "cams": {cam}, "mean": p})
    out = [(cl["mean"], len(cl["cams"])) for cl in clusters]
    strong = [p for p, n in out if n >= 2]
    # Einzelkamera-Kandidat direkt neben einem belegten Cluster = zweiter, verdeckter Dart
    out = [(p, n if n >= 2 or not any(np.linalg.norm(p - q) < radius for q in strong) else 1.5) for p, n in out]
    return sorted(out, key=lambda t: -t[1])


def board_tips(frame, empty, H):
    return [to_board(H, t) for t in tips_px(frame, empty)]


DOWN = (0, 1)  # Spitze liegt im Bild unten (Aufbau der Dev-Kameras)


def tip_direction(H, radius=100.0):
    """Bildrichtung (eine von (0,1), (0,-1), (1,0), (-1,0)), in der die Dartspitze liegt. Der Dart steht senkrecht
    im Board, der Flight zeigt zur Kamera und wandert im Bild zur fernen Seite der Boardebene (Fluchtpunkt der
    Boardnormalen); die Spitze liegt daher auf der Seite, auf der das Board groesser erscheint (naeher an der
    Kamera). Die Seite folgt aus H: Gradient des Abbildungsmassstabs (px je mm) ueber das Board. Gemessen an zwei
    Aufbauten (Kameras ueber und unter dem Board). Unklar (flacher Gradient): DOWN wie bisher."""
    Hi = np.linalg.inv(H)

    def img(q):
        return cv2.perspectiveTransform(np.float32([[q]]), Hi)[0, 0].astype(float)

    pts, scale = [], []
    for k in range(12):
        a = 2 * np.pi * k / 12
        q = (radius * np.sin(a), -radius * np.cos(a))
        p = img(q)
        pts.append(p)
        scale.append(np.sqrt(np.linalg.norm(img((q[0] + 1, q[1])) - p) * np.linalg.norm(img((q[0], q[1] + 1)) - p)))
    pts, scale = np.array(pts), np.array(scale)
    if scale.std() < 0.02 * scale.mean():
        return DOWN
    g = (pts - pts.mean(0)).T @ (scale - scale.mean())  # Richtung, in der der Massstab waechst = Spitzenseite
    n = np.linalg.norm(g)
    if n < 1e-9:
        return DOWN
    t = g / n
    if t[1] > 0.5:  # im Zweifel (und nach unten) wie bisher
        return DOWN
    if abs(t[1]) >= abs(t[0]):
        return (0, -1)
    return (1, 0) if t[0] > 0 else (-1, 0)


def _to_down(arr, tdir):
    """Bild/Maske so drehen, dass die Spitzenseite unten liegt; zurueck mit _from_down (Koordinaten)."""
    if tdir == (0, -1):
        return arr[::-1]
    if tdir == (1, 0):  # Spitze rechts -> Transponieren: x wird y
        return arr.swapaxes(0, 1)
    if tdir == (-1, 0):
        return arr.swapaxes(0, 1)[::-1]
    return arr


def _to_down_point(pt, tdir, shape):
    """Punkt im Originalbild -> gedrehtes Bild (Gegenstueck zu _from_down)."""
    x, y = pt
    h, w = shape[:2]
    if tdir == (0, -1):
        return x, h - 1 - y
    if tdir == (1, 0):
        return y, x
    if tdir == (-1, 0):
        return y, w - 1 - x
    return x, y


def _from_down(pt, tdir, shape):
    """Punkt (x, y) im gedrehten Bild -> Originalbild. shape = Form des Originalbilds."""
    x, y = pt
    h, w = shape[:2]
    if tdir == (0, -1):
        return x, h - 1 - y
    if tdir == (1, 0):
        return y, x
    if tdir == (-1, 0):
        return w - 1 - y, x
    return x, y


def new_dart_tip(post, pre, thresh=30, tdir=DOWN):
    """Spitze des Darts, der zwischen zwei stabilen Bildern neu dazugekommen ist (hinterster Kandidat in Richtung
    tdir, siehe tip_direction)."""
    mask = cv2.absdiff(_gray(post), _gray(pre)) > thresh
    tips = tips_from_diff(np.ascontiguousarray(_to_down(mask, tdir)))
    if not tips:
        return None
    return _from_down(max(tips, key=lambda t: t[1]), tdir, mask.shape)


def dart_axis(post, pre, tip, H, thresh=30, tdir=DOWN):
    """Achse des neuen Darts im Bild, auf die Boardebene projiziert: (Punkt, Einheitsrichtung) in mm oder None.
    Die Achse laeuft durch die Spitze, auch wenn deren unteres Ende verdeckt oder zu kontrastarm ist. Die Linien
    mehrerer Kameras schneiden sich in der Spitze (intersect_axes). tdir: Spitzenseite (tip_direction); gerechnet wird
    im gedrehten Bild (Spitze unten), das Ergebnis liegt wieder in Boardkoordinaten."""
    full = cv2.absdiff(_gray(post), _gray(pre)) > thresh
    if tdir != DOWN:
        tip = _to_down_point(tip, tdir, full.shape)
    mask = cv2.morphologyEx(np.ascontiguousarray(_to_down(full, tdir)).astype(np.uint8), cv2.MORPH_CLOSE,
                            np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask)
    h, w = mask.shape
    tx, ty = int(np.clip(tip[0], 0, w - 1)), int(np.clip(tip[1], 0, h - 1))
    y0, x0 = max(0, ty - 40), max(0, tx - 40)
    best, bd = None, 1e9  # Komponente, die der Spitze am naechsten liegt
    win = lab[y0:ty + 41, x0:tx + 41]
    for i in range(1, n):
        if st[i, 4] < 150:
            continue
        ys, xs = np.nonzero(win == i)
        if len(xs):
            d = np.min(np.hypot(xs + x0 - tx, ys + y0 - ty))
            if d < bd:
                best, bd = i, d
    if best is None:
        return None
    ys, xs = np.nonzero(lab == best)
    if ys.max() - ys.min() < 25:
        return None
    # Mittellinie: je Bildzeile die Mitte der Maske, Gerade x = a*y + b (ein Dart steht im Bild eher senkrecht);
    # zweiter Durchgang ohne die 30 % am weitesten abweichenden Zeilen (Flightraender, Schatten)
    lo, hi = np.full(h, w), np.full(h, -1)
    np.minimum.at(lo, ys, xs)
    np.maximum.at(hi, ys, xs)
    yy = np.nonzero(hi >= 0)[0].astype(float)
    xx = (lo[hi >= 0] + hi[hi >= 0]) / 2.0
    a, b = np.polyfit(yy, xx, 1)
    resid = np.abs(xx - (a * yy + b))
    keep = resid < max(3.0, np.percentile(resid, 70))
    a, b = np.polyfit(yy[keep], xx[keep], 1)
    ends = np.float32([[_from_down((a * yy.max() + b, yy.max()), tdir, full.shape),
                        _from_down((a * yy.min() + b, yy.min()), tdir, full.shape)]])
    p_bot, p_top = cv2.perspectiveTransform(ends, H)[0]
    d = p_top - p_bot
    if np.linalg.norm(d) < 1e-6:
        return None
    return p_bot.astype(float), (d / np.linalg.norm(d)).astype(float)


def intersect_axes(lines):
    """Punkt mit der kleinsten Summe der quadrierten Abstaende zu den Achsen; None, wenn sie fast parallel sind."""
    A, rhs = np.zeros((2, 2)), np.zeros(2)
    for p, d in lines:
        P = np.eye(2) - np.outer(d, d)
        A += P
        rhs += P @ p
    if abs(np.linalg.det(A)) < 0.05:
        return None
    return np.linalg.solve(A, rhs)


CONSISTENT_MM = 20.0


def intersect_consistent(items, tol=CONSISTENT_MM):
    """Achsenschnitt nur mit Kameras, deren Achse zu ihrer eigenen Spitze passt. items: [(Spitzenpunkt mm, Achse)].
    Liegt der Schnitt aller Achsen weiter als tol von der Spitze einer Kamera entfernt (eine falsche Achse zieht ihn
    weg), wird jede Kamera einmal weggelassen und der Schnitt der uebrigen genommen, wenn der alle ihre Spitzen auf
    tol trifft (bester Kandidat). Sonst, und bei weniger als drei Kameras, wie intersect_axes ueber alle."""
    x = intersect_axes([l for _, l in items])
    if x is None or len(items) < 3:
        return x
    worst = max(np.linalg.norm(x - p) for p, _ in items)
    if worst <= tol:
        return x
    best = None
    for k in range(len(items)):
        rest = [it for j, it in enumerate(items) if j != k]
        y = intersect_axes([l for _, l in rest])
        if y is None:
            continue
        cost = max(np.linalg.norm(y - p) for p, _ in rest)
        if best is None or cost < best[0]:
            best = (cost, y)
    return best[1] if best and best[0] <= tol and best[0] < worst else x


def medoid(points):
    """Punkt mit der geringsten Summe der Abstaende zu den anderen (robust gegen einen Ausreisser)."""
    pts = [np.asarray(p, float) for p in points]
    return min(pts, key=lambda p: sum(np.linalg.norm(p - q) for q in pts))


def fuse_vote(points, name):
    """Position aus den Punkten mehrerer Kameras: Sieht die Mehrheit dasselbe Feld (name(p)), gewinnt dieses Feld
    (Medoid der Mehrheit). Sonst Medoid aller Punkte. Nicht mitteln: liegen zwei Punkte im inneren und aeusseren
    Single, laege das Mittel im Triple dazwischen."""
    names = [name(p) for p in points]
    best = max(set(names), key=names.count)
    if names.count(best) * 2 > len(names):
        return medoid([p for p, n in zip(points, names) if n == best])
    return medoid(points)
