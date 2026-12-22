"""Fusion der Dartachsen: eine falsche Achse darf den Schnitt nicht aus dem Feld ziehen (Dart vom 19.10., 11:26:12)."""
import numpy as np

from openautoscore import calib
from openautoscore.detect import intersect_consistent
from openautoscore.tracker import Tracker


def seg(p):
    return calib.segment_info(p)[1]["name"]


def item(tip, point, direction):
    d = np.array(direction, float)
    return np.array(tip, float), (np.array(point, float), d / np.linalg.norm(d))


# Kamera 20 und 21 sehen S20 bei y=-135 (Achsen schneiden sich dort), Kamera 22 hat eine falsche Spitze weit
# ausserhalb und eine Achse, die an der Spitze der anderen vorbeilaeuft (Werte aus dem Journal)
REAL = [
    item((16.8, -134.4), (16.96, -134.29), (-0.7328, 0.6804)),
    item((262.7, -264.5), (262.85, -271.15), (0.945, -0.327)),  # falsche Achse (Kamera 22)
    item((14.6, -150.0), (14.37, -148.71), (-0.2612, -0.9653)),
]


def test_wrong_axis_is_left_out():
    # Alte Regel (alle Achsen): Schnitt bei y=-166, also D20 (zu weit aussen)
    from openautoscore.detect import intersect_axes
    assert seg(intersect_axes([l for _, l in [REAL[0], REAL[1], REAL[2]]])) == "D20"
    x = intersect_consistent(REAL)
    assert seg(x) == "S20"


def test_tracker_fuse_uses_consistent_subset():
    d = {"pts": [t for t, _ in REAL], "lines": [l for _, l in REAL], "line_pts": [t for t, _ in REAL]}
    assert seg(Tracker._fuse(d)) == "S20"


def test_two_cameras_unchanged():
    from openautoscore.detect import intersect_axes
    two = [REAL[0], REAL[2]]
    assert np.allclose(intersect_consistent(two), intersect_axes([l for _, l in two]))


def test_consistent_axes_unchanged():
    from openautoscore.detect import intersect_axes
    tip = np.array([10.0, -120.0])
    lines = [(tip, (tip + np.array([40.0, 0]), np.array([-1.0, 0.0]))),
             (tip, (tip + np.array([0, 40.0]), np.array([0.0, -1.0]))),
             (tip, (tip + np.array([30.0, 30.0]), np.array([-1.0, -1.0]) / np.sqrt(2)))]
    assert np.allclose(intersect_consistent(lines), intersect_axes([l for _, l in lines]))


def test_two_cameras_axis_near_second_tip():
    # Dart vom 21.10., 17:08:21 (S20): cam21 fehlte, cam20 meldete S1 mit einer Spitze ~47 mm neben dem Achsenschnitt,
    # cam22 S20 direkt daneben. Frueher wurde der Schnitt am Punkt der ersten Kamera gemessen und verworfen.
    two = [item((35.9, -137.9), (32.45, -138.72), (0.9755, -0.2201)),
           item((-11.2, -127.5), (-10.76, -127.52), (-0.4634, 0.8861))]
    d = {"pts": [t for t, _ in two], "lines": [l for _, l in two], "line_pts": [t for t, _ in two]}
    assert seg(Tracker._fuse(d)) == "S20"
