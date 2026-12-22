"""Takeout-Ende: "Board leer" zaehlt nur im Boardbereich, Hintergrund/Raumlicht ausserhalb darf nicht stoeren."""
import numpy as np
import pytest

from openautoscore.tracker import Tracker

W, H_PX = 1280, 720
CENTER = (640, 360)
# 1 Bildpixel = 1 mm, Boardmitte in der Bildmitte: Maske = Kreis mit 200 px Radius
H = np.array([[1.0, 0, -CENTER[0]], [0, 1.0, -CENTER[1]], [0, 0, 1]])


def empty_image():
    rng = np.random.default_rng(1)
    return rng.integers(60, 140, (H_PX, W, 3), dtype=np.uint8)


def with_background_change(img):
    """Hintergrund aendert sich stark (Raumlicht), im Boardbereich bleibt alles gleich."""
    out = img.copy()
    out[:, :400] = np.clip(out[:, :400].astype(int) + 90, 0, 255).astype(np.uint8)  # links ausserhalb des Kreises
    return out


def with_object_on_board(img):
    out = img.copy()
    out[330:400, 600:680] = 255  # Hand/Dart im Boardbereich
    return out


def run(tr, frame, n=8):
    out = []
    for _ in range(n):
        out += tr.push({20: frame, 21: frame})
    return out


@pytest.fixture
def tracker():
    e = empty_image()
    tr = Tracker({20: e, 21: e}, {20: H, 21: H})
    tr.takeout = True
    return tr, e


def test_takeout_ends_despite_background_change(tracker):
    tr, e = tracker
    events = [s["event"] for s in run(tr, with_background_change(e))]
    assert "Takeout finished" in events


def test_takeout_does_not_end_with_object_on_board(tracker):
    tr, e = tracker
    events = [s["event"] for s in run(tr, with_object_on_board(e))]
    assert "Takeout finished" not in events


def test_whole_frame_diff_would_block(tracker):
    """Dokumentiert den alten Fehler: ohne Maske sieht die Kamera das Board nie leer."""
    tr, e = tracker
    for cam in tr.cams.values():
        cam.mask = None
    assert "Takeout finished" not in [s["event"] for s in run(tr, with_background_change(e))]
