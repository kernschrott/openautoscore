"""Tracker: ref je Dart, Bilder im lazy-Modus nur fuer keep() und die Stichprobe."""
import json

import numpy as np
import pytest

from openautoscore.tracker import Tracker


@pytest.fixture
def make(tmp_path):
    def _make(**kw):
        empty = np.zeros((72, 128, 3), np.uint8)
        return Tracker({20: empty}, {20: np.eye(3)}, debug_dir=tmp_path / "debug", journal=tmp_path / "j.jsonl", **kw)

    return _make


def throw(tr, x, y=0.0):
    """Einen Dart direkt melden (Board-Punkt in mm), Bild als Platzhalter."""
    tr.tick += 20  # ausserhalb von merge_ticks
    pic = np.zeros((8, 16, 3), np.uint8)
    img = tr._save_debug(20, pic, pic)  # wie push(): schreibt im Standardmodus sofort
    return tr._add_dart(20, np.array([x, y], float), img)


def files(tmp_path):
    d = tmp_path / "debug"
    return sorted(p.name for p in d.glob("*.jpg")) if d.exists() else []


def test_state_carries_ref(make):
    tr = make()
    st = throw(tr, 0, -50)
    assert st["throws"][0]["ref"] == tr.darts[0]["ref"]
    assert throw(tr, 0, -60)["throws"][1]["ref"] != st["throws"][0]["ref"]


def test_eager_mode_writes_every_image(make, tmp_path):
    tr = make()
    throw(tr, 0, -50)
    assert len(files(tmp_path)) == 1


def test_lazy_mode_keeps_only_corrected(make, tmp_path):
    tr = make(lazy_images=True)
    throw(tr, 0, -50)
    throw(tr, 0, -60)
    assert files(tmp_path) == []
    ref = tr.darts[1]["ref"]
    names = tr.keep(ref)
    assert names == files(tmp_path) and len(names) == 1
    assert tr.keep("gibt-es-nicht") == []
    tr.reset()
    entry = json.loads((tmp_path / "j.jsonl").read_text().splitlines()[0])
    assert [d["obs"][0]["image"] for d in entry["darts"]] == [None, names[0]]
    assert [d["ref"] for d in entry["darts"]][1] == ref


def test_lazy_mode_sample_saves_every_nth_uncorrected(make, tmp_path):
    tr = make(lazy_images=True, sample=2)
    for y in (-50, -60, -70):
        throw(tr, 0, y)
    tr.keep(tr.darts[0]["ref"])  # korrigiert: zaehlt nicht fuer die Stichprobe
    tr.reset()
    assert len(files(tmp_path)) == 2  # Dart 1 (korrigiert) + Dart 3 (2. unkorrigierter)



def three_cams():
    empty = np.zeros((72, 128, 3), np.uint8)
    tr = Tracker({c: empty for c in (20, 21, 22)}, {c: np.eye(3) for c in (20, 21, 22)})
    tr.tick += 20
    return tr


def test_reports_moved_position_same_segment():
    """Weitere Kamera verschiebt den Punkt (gleiches Feld): sofort neu melden, nicht erst mit dem naechsten Dart."""
    tr = three_cams()
    first = tr._add_dart(20, np.array([0.0, -50.0]))
    assert tr._add_dart(21, np.array([0.0, -52.0])) is None  # Medoid zweier Punkte: bleibt beim ersten
    st = tr._add_dart(22, np.array([0.0, -56.0]))  # Medoid wird -52: 2 mm verschoben
    assert st["event"] == "Dart corrected" and st["numThrows"] == 1
    assert st["throws"][0]["segment"]["name"] == first["throws"][0]["segment"]["name"]
    assert st["throws"][0]["coords"] != first["throws"][0]["coords"]


def test_small_move_not_reported():
    tr = three_cams()
    tr._add_dart(20, np.array([0.0, -50.0]))
    tr._add_dart(21, np.array([0.0, -50.5]))
    assert tr._add_dart(22, np.array([0.0, -51.0])) is None  # Medoid -50,5: nur 0,5 mm
