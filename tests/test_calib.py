"""Kalibrierung: gute Bilder ergeben eine stimmige Homographie, eine falsche Blockmenge wird abgelehnt (Issue #11).
Bilder: tests/data (aus dem frueheren frames/final; sie zeigen Darts, reichen aber fuer die Bloecke)."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from openautoscore import calib

DATA = Path(__file__).resolve().parent / "data"
# Lage der aufgedruckten 20 in diesen Bildern (Kameraaufbau damals), unabhaengig von der lokalen config.toml
LABEL20 = {20: (310, 335), 21: (830, 238), 22: (1000, 632)}


def _img(name):
    img = cv2.imread(str(DATA / f"{name}.jpg"))
    assert img is not None, name
    return img


@pytest.mark.parametrize("cam", [20, 21, 22])
def test_calibrate_good_image_is_plausible(cam):
    info = {}
    calib.calibrate(_img(f"r3_cam{cam}"), LABEL20[cam], info=info)
    assert info["block_err_mm"] <= calib.MAX_BLOCK_ERR_MM
    assert info["rot_ratio"] >= calib.MIN_ROT_RATIO


def test_calibrate_finds_spurious_blob_among_22():
    # r4_cam20: bei festen Stufen 22 Blobs (ein Fremdfleck), frueher Fehler, jetzt stimmige Kalibrierung
    info = {}
    calib.calibrate(_img("r4_cam20"), LABEL20[20], info=info)
    assert info["block_err_mm"] <= calib.MAX_BLOCK_ERR_MM


def test_calibrate_rejects_wrong_block_set():
    # r2_cam20: frueher wurde eine Blobmenge mit 70 mm Radienfehler still akzeptiert (falsche Koordinaten)
    with pytest.raises(ValueError, match="Kalibrierung fehlgeschlagen"):
        calib.calibrate(_img("r2_cam20"), LABEL20[20])


def test_calibrate_rejects_ambiguous_label20():
    # Klick genau zwischen den projizierten Positionen zweier Drehungen: keine Drehung ist eindeutig, also Fehler
    # statt blind die naechste zu nehmen (Segmentmuster wiederholen sich alle 36 Grad)
    img = _img("r3_cam21")
    bull, groups = calib._groups(calib._green_blobs(img, 60, 110))
    proj = []
    for ai in range(10):
        H = calib._homography(bull, groups, ai)
        proj.append(cv2.perspectiveTransform(np.float32([[[0.0, -calib.R_LABEL]]]), np.linalg.inv(H))[0, 0])
    d = sorted(range(10), key=lambda k: np.linalg.norm(proj[k] - np.array(LABEL20[21])))
    mid = (proj[d[0]] + proj[d[1]]) / 2
    with pytest.raises(ValueError, match="Kalibrierung fehlgeschlagen"):
        calib.calibrate(img, tuple(mid))
