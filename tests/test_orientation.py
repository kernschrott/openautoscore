"""Spitzenseite je Kamera aus der Kalibrierung (detect.tip_direction) und Spitzensuche in jeder Bildorientierung."""
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest

from openautoscore import config
from openautoscore.detect import DOWN, dart_axis, new_dart_tip, tip_direction

ROOT = Path(__file__).resolve().parent.parent


def _homography(near):
    """H (Bild -> mm) fuer ein Board, dessen Seite `near` ("top", "bottom", "left", "right") im Bild groesser erscheint."""
    board = np.float32([[-170, -170], [170, -170], [170, 170], [-170, 170]])
    w = 500
    img = {"top": [[240, 100], [1040, 100], [1000, 620], [280, 620]],
           "bottom": [[280, 100], [1000, 100], [1040, 620], [240, 620]],
           "left": [[240, 100], [1000, 160], [1000, 560], [240, 620]],
           "right": [[280, 160], [1040, 100], [1040, 620], [280, 560]]}[near]
    return cv2.getPerspectiveTransform(np.float32(img), board)


@pytest.mark.parametrize("near,expected", [("top", (0, -1)), ("bottom", DOWN), ("left", (-1, 0)), ("right", (1, 0))])
def test_tip_direction_follows_the_larger_side(near, expected):
    assert tip_direction(_homography(near)) == expected


def test_tip_direction_flat_view_keeps_legacy():
    board = np.float32([[-170, -170], [170, -170], [170, 170], [-170, 170]])
    img = np.float32([[300, 100], [980, 100], [980, 620], [300, 620]])
    assert tip_direction(cv2.getPerspectiveTransform(img, board)) == DOWN


def _dart(shape=(400, 400)):
    """Differenzbild eines Darts mit der Spitze unten (Flight oben): Schaft x 100-106 bis y 200, Flight breit oben."""
    img = np.zeros(shape + (3,), np.uint8)
    img[100:200, 100:107] = 255
    img[60:100, 88:119] = 255
    return img, (103, 199)


# (Abbildung des Bilds, Spitzenseite, Abbildung eines Punkts (x, y))
def _variants(h=400, w=400):
    return [
        ("down", DOWN, lambda im: im, lambda p: p),
        ("up", (0, -1), lambda im: im[::-1], lambda p: (p[0], h - 1 - p[1])),
        ("right", (1, 0), lambda im: im.swapaxes(0, 1), lambda p: (p[1], p[0])),
        ("left", (-1, 0), lambda im: im.swapaxes(0, 1)[:, ::-1], lambda p: (h - 1 - p[1], p[0])),
    ]


@pytest.mark.parametrize("name,tdir,warp,mp", _variants())
def test_new_dart_tip_in_every_orientation(name, tdir, warp, mp):
    post, tip = _dart()
    pre = np.zeros_like(post)
    found = new_dart_tip(np.ascontiguousarray(warp(post)), np.ascontiguousarray(warp(pre)), tdir=tdir)
    assert found is not None
    assert np.hypot(*(np.array(found) - np.array(mp(tip)))) < 6, (name, found, mp(tip))


@pytest.mark.parametrize("name,tdir,warp,mp", _variants())
def test_dart_axis_in_every_orientation(name, tdir, warp, mp):
    """Die Achse ist in jeder Orientierung dieselbe Gerade (bei H = Einheit: das Bild selbst)."""
    post, tip = _dart()
    pre = np.zeros_like(post)
    wp, wq = np.ascontiguousarray(warp(post)), np.ascontiguousarray(warp(pre))
    line = dart_axis(wp, wq, mp(tip), np.eye(3), tdir=tdir)
    assert line is not None
    p, d = line
    ref = np.array(mp((103, 150)), float)
    rel = ref - p
    assert abs(rel[0] * d[1] - rel[1] * d[0]) < 4  # Punkt auf der Achse liegt auf der Geraden


def test_label20_is_optional(tmp_path):
    path = tmp_path / "config.toml"
    shutil.copy(ROOT / "packaging/config.default.toml", path)
    cfg = config.load(path)
    assert all(c.label20 is None for c in cfg.cameras.values())
    cfg.set_label20(21, (100.4, 200.6))
    assert config.load(path).cameras[21].label20 == (100, 201)
    assert config.load(path).cameras[20].label20 is None
    cfg.clear_label20(21)
    assert config.load(path).cameras[21].label20 is None
    assert "label20 =" not in path.read_text()
