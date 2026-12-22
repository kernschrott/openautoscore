"""Wurfereignisse aus einer Bildfolge: stabile Phasen finden und je Phase den neuen Dart ableiten."""
import cv2
import numpy as np


def _g(img):
    return cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0)


def activity(frames, empty, thresh=40):
    """Anteil (%) der Pixel, die vom leeren Board abweichen, je Bild."""
    e = _g(empty)
    return np.array([(cv2.absdiff(_g(f), e) > thresh).mean() * 100 for f in frames])


def stable_phases(frames, min_len=5, motion=0.03, thresh=25):
    """[(start, ende)] Indizes, in denen sich das Bild nicht bewegt (kein Dart im Flug, keine Hand)."""
    g = [_g(f) for f in frames]
    still = [False] + [(cv2.absdiff(g[i], g[i - 1]) > thresh).mean() * 100 < motion for i in range(1, len(g))]
    phases, i = [], 0
    while i < len(still):
        if still[i]:
            j = i
            while j + 1 < len(still) and still[j + 1]:
                j += 1
            if j - i + 1 >= min_len:
                phases.append((i, j))
            i = j + 1
        else:
            i += 1
    return phases


def dart_events(frames, empty, rise=0.03):
    """Indizes (Phase-Ende-Frame vor/nach) je neuem Dart: [(pre_idx oder None, post_idx)].

    Ein neuer Dart = naechste stabile Phase mit hoeherer Abweichung vom leeren Board als die vorige."""
    act = activity(frames, empty)
    events, prev = [], (None, 0.0)  # (Frame-Index der Basis, Abweichung); None = leeres Referenzbild
    for a, b in stable_phases(frames):
        level = float(np.median(act[a:b + 1]))
        if level - prev[1] > rise:
            events.append((prev[0], b))
        if level > prev[1] - rise:  # Ausreisser nach unten (Hand verdeckt) nicht als Basis
            prev = (b, level)
    return events
