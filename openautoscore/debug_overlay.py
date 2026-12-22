"""Live-Bild mit Overlay fuer den Debug-Modus: Ringe der Kalibrierung, erkannte Spitzen je Kamera, fusionierter Punkt."""
import cv2
import numpy as np

from . import calib

RING = (255, 0, 255)  # BGR
TIP = (0, 255, 0)
FUSED = (0, 255, 255)


def _text(img, text, org, color=(255, 255, 255), scale=0.6):
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def draw_debug(frame, H, darts, cam, title):
    """Kopie von `frame` mit Overlay. H: Bild -> Boardebene (mm) oder None (nicht kalibriert). darts: Liste von
    {"n", "pos": [x, y] mm, "segment", "obs": [{"cam", "segment", "tip_px"}]} (Tracker.debug_snapshot)."""
    out = frame.copy()
    if H is not None:
        Hi = np.linalg.inv(H)

        def px(x, y):
            return cv2.perspectiveTransform(np.float32([[[x, y]]]), Hi)[0, 0]

        for r in calib.BOARD.values():
            poly = [px(r * np.sin(a), -r * np.cos(a)) for a in np.linspace(0, 2 * np.pi, 120)]
            cv2.polylines(out, [np.int32(poly)], True, RING, 1, cv2.LINE_AA)
        for d in darts:
            fx, fy = (int(v) for v in px(*d["pos"]))
            cv2.drawMarker(out, (fx, fy), FUSED, cv2.MARKER_CROSS, 18, 2, cv2.LINE_AA)
            _text(out, f"{d['n']}: {d['segment']}", (fx + 10, fy - 10), FUSED)
            for o in d["obs"]:
                if o["cam"] == cam and o.get("tip_px"):
                    tx, ty = (int(v) for v in o["tip_px"])
                    cv2.circle(out, (tx, ty), 9, TIP, 2, cv2.LINE_AA)
                    _text(out, o["segment"], (tx + 12, ty + 22), TIP, 0.5)
    _text(out, title, (12, 28))
    return out
