"""Debug-Overlay: Ringe, Spitze und fusionierter Punkt werden ins Bild gezeichnet."""
import numpy as np

from openautoscore.debug_overlay import draw_debug

H = np.array([[1.0, 0, -640], [0, 1.0, -360], [0, 0, 1]])  # 1 Bildpixel = 1 mm


def test_overlay_draws_without_touching_the_input():
    frame = np.zeros((720, 1280, 3), np.uint8)
    darts = [{"n": 1, "pos": [0.0, -100.0], "segment": "T20",
              "obs": [{"cam": 20, "segment": "T20", "tip_px": [640.0, 260.0]},
                      {"cam": 21, "segment": "S5", "tip_px": [100.0, 100.0]}]}]
    out = draw_debug(frame, H, darts, 20, "Links | Throw | 1 Dart(s)")
    assert out.shape == frame.shape and out.any()
    assert not frame.any()  # Eingabe bleibt unveraendert
    # Spitze dieser Kamera (cam 20) ist eingezeichnet, die der anderen Kamera nicht
    assert out[260 - 9:260 + 9, 640 - 9:640 + 9].any()
    assert not out[100 - 9:100 + 9, 100 - 9:100 + 9].any()


def test_overlay_without_calibration_still_shows_title():
    frame = np.zeros((720, 1280, 3), np.uint8)
    out = draw_debug(frame, None, [], 20, "nicht kalibriert")
    assert out.any()
