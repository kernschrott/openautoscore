"""Diagnose: warum hat eine Kamera einen Dart nicht gemeldet (rein beobachtend, Verhalten bleibt gleich)."""
import numpy as np
import pytest

from openautoscore import diag as diag_module
from openautoscore.diag import Diag
from openautoscore.tracker import Tracker

W, H_PX = 1280, 720
H = np.array([[1.0, 0, -640], [0, 1.0, -360], [0, 0, 1]])  # 1 Bildpixel = 1 mm, Boardmitte in der Bildmitte


def empty_image():
    return np.random.default_rng(1).integers(100, 140, (H_PX, W, 3), dtype=np.uint8)


def with_dart(img):
    out = img.copy()
    out[360:470, 630:642] = 255  # senkrechter Stab: Spitze unten
    return out


def noise(seed):
    return np.random.default_rng(seed).integers(0, 255, (H_PX, W, 3), dtype=np.uint8)


def run(frames_for, ticks=30, **kw):
    """frames_for(tick) -> {cam: Bild}. Liefert (Tracker, Events)."""
    e = empty_image()
    tr = Tracker({20: e, 21: e}, {20: H, 21: H}, **kw)
    tr.names = {20: "Links", 21: "Mitte"}
    tr.diag_messages = True
    events = []
    for t in range(1, ticks + 1):
        events += tr.push(frames_for(t, e))
    return tr, events


def dart_on_cam20_only(cam21):
    def frames(t, e):
        return {20: with_dart(e) if t >= 7 else e, 21: cam21(t, e)}
    return frames


def test_missing_camera_without_change_has_no_stable_phase():
    tr, _ = run(dart_on_cam20_only(lambda t, e: e))
    d = tr.darts[0]["diag"]
    assert d["seen"] == [20]
    assert d["missing"][21]["reason"] == "keine_stabile_phase"


def test_missing_camera_with_flicker_but_no_rise():
    flicker = lambda t, e: with_dart(e) if t == 7 else e  # kurzer Schatten, danach wieder leer
    tr, _ = run(dart_on_cam20_only(flicker))
    assert tr.darts[0]["diag"]["missing"][21]["reason"] == "no_rise"


def test_missing_camera_with_unruhiges_bild():
    tr, _ = run(dart_on_cam20_only(lambda t, e: noise(t)))
    assert tr.darts[0]["diag"]["missing"][21]["reason"] == "unruhig"


def test_message_names_cameras_and_reason():
    tr, _ = run(dart_on_cam20_only(lambda t, e: e))
    msgs = tr.pop_messages()
    # nur Links hat den Dart gemeldet: Warnung "nur eine Kamera", dazu der Grund der fehlenden Kamera
    assert any(level == "warn" and "Dart 1" in text and "Links" in text and "nur eine Kamera" in text
               and "Mitte: keine ruhige Phase" in text for level, text in msgs), msgs
    assert tr.pop_messages() == []


def test_diagnosis_does_not_change_behaviour(monkeypatch):
    frames = dart_on_cam20_only(lambda t, e: with_dart(e) if t == 7 else e)
    _, with_diag = run(frames)
    monkeypatch.setattr(Diag, "tick", lambda *a, **k: None)
    monkeypatch.setattr(Diag, "note", lambda *a, **k: None)
    _, without = run(frames)
    assert [e["event"] for e in with_diag] == [e["event"] for e in without] and with_diag
    assert [t["segment"]["name"] for e in with_diag for t in e["throws"]] == \
        [t["segment"]["name"] for e in without for t in e["throws"]]


def test_priority_prefers_late_over_no_rise():
    d = Diag(merge_ticks=8)
    d.note(12, 21, "no_rise", delta=0.0, rise=0.03)
    d.note(13, 21, "late", delay=9, dist=3.0, dropped=False)
    res = d.diagnose({"tick": 10, "cams": {20}}, [20, 21])
    assert res["missing"][21]["reason"] == "late" and res["missing"][21]["delay"] == 9


def test_notes_outside_window_are_ignored():
    d = Diag(merge_ticks=8)
    d.note(100, 21, "no_tip")
    res = d.diagnose({"tick": 10, "cams": {20}}, [20, 21])
    assert res["missing"][21]["reason"] == "keine_stabile_phase"


def test_outlier_far_from_two_agreeing_cameras():
    from openautoscore.diag import outliers
    assert outliers({20: (16.8, -134.4), 21: (14.6, -150.0), 22: (262.7, -264.5)}) == {22: pytest.approx(273, abs=2)}


def test_no_outlier_when_all_disagree_or_only_two_cameras():
    from openautoscore.diag import outliers
    assert outliers({20: (0, 0), 21: (150, 0), 22: (0, 150)}) == {}  # Fehlwurf, alle verschieden
    assert outliers({20: (0, 0), 21: (300, 0)}) == {}
    assert outliers({20: (0, 0), 21: (10, 5), 22: (20, 0)}) == {}  # alle nah beieinander


def test_no_outlier_for_misses_outside_the_board():
    from openautoscore.diag import outliers
    # drei Kameras sehen den Dart in der Matte, durch die Parallaxe weit verstreut: kein Ausreisser
    assert outliers({20: (230, 120), 21: (220, 150), 22: (-100, 310)}) == {}


def test_uncertain_one_camera_or_two_disagreeing():
    from openautoscore.diag import uncertain
    assert uncertain({20: "S20"}) == "nur eine Kamera"
    assert uncertain({20: "D18", 22: "S20"}) == "zwei Kameras uneinig"
    assert uncertain({20: "S20", 22: "S20"}) is None  # zwei einig
    assert uncertain({20: "S20", 21: "S20", 22: "S5"}) is None  # drei: Mehrheit
    assert uncertain({20: "M18", 22: "0"}) is None  # beide Fehlwurf, nur unterschiedlich benannt


def test_two_disagreeing_cameras_are_flagged_unsure_in_the_panel():
    e = empty_image()
    tr = Tracker({20: e, 21: e, 22: e}, {20: H, 21: H, 22: H})
    tr.names = {20: "Links", 21: "Mitte", 22: "Rechts"}
    tr.diag_messages = True
    # Dart, den Links als D18 und Rechts als S20 sah (Mitte nichts): das Fusionsergebnis ist ein Muenzwurf
    tr.darts.append({
        "tick": 5, "cams": {20, 22}, "pos": np.array([81.0, -145.0]), "ref": "r1",
        "pts": [np.array([81.0, -145.0]), np.array([-5.0, -112.0])],
        "obs": [{"cam": 20, "segment": "D18", "tip_px": [1, 1]}, {"cam": 22, "segment": "S20", "tip_px": [1, 1]}],
    })
    tr._finish_windows(force=True)
    d = tr.darts[0]["diag"]
    assert d["unsure"] == "zwei Kameras uneinig"
    (level, text), = tr.pop_messages()
    assert level == "unsure" and "uneinig: Links D18 / Rechts S20" in text and "Mitte:" in text, text


def test_three_agreeing_cameras_are_not_unsure():
    e = empty_image()
    tr = Tracker({20: e, 21: e, 22: e}, {20: H, 21: H, 22: H})
    tr.diag_messages = True
    p = np.array([0.0, -120.0])
    tr.darts.append({"tick": 5, "cams": {20, 21, 22}, "pos": p, "ref": "r1", "pts": [p, p, p],
                     "obs": [{"cam": c, "segment": "S20", "tip_px": [1, 1]} for c in (20, 21, 22)]})
    tr._finish_windows(force=True)
    assert "unsure" not in tr.darts[0]["diag"]
    (level, _), = tr.pop_messages()
    assert level == "info"


def test_no_rise_note_has_board_change():
    flicker = lambda t, e: with_dart(e) if t == 7 else e
    tr, _ = run(dart_on_cam20_only(flicker))
    m = tr.darts[0]["diag"]["missing"][21]
    assert m["reason"] == "no_rise" and "change" in m and m["change"] >= 0


def test_phases_record_every_evaluated_phase():
    tr, _ = run(dart_on_cam20_only(lambda t, e: e))
    seen = [p for p in tr.phases if p["tip"]]
    assert [p["cam"] for p in seen] == [20]
    assert seen[0]["change"] > 0  # der neue Stab liegt im Boardbereich
    assert all({"tick", "cam", "delta", "change", "tip"} <= set(p) for p in tr.phases)


def test_board_change_does_not_change_behaviour(monkeypatch):
    from openautoscore import tracker as tracker_module
    frames = dart_on_cam20_only(lambda t, e: with_dart(e) if t == 7 else e)
    _, with_change = run(frames)
    monkeypatch.setattr(tracker_module._Cam, "base_change", lambda self, g: 0.0)
    _, without = run(frames)
    assert [e["event"] for e in with_change] == [e["event"] for e in without] and with_change
    assert [t["segment"]["name"] for e in with_change for t in e["throws"]] == \
        [t["segment"]["name"] for e in without for t in e["throws"]]
