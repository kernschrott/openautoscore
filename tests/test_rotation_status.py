"""Drehung je Kamera fuer das Frontend (info["rotation"]): automatisch, Klick als Rueckfall, Klick noetig, Klick passt
nicht. Fehlt nur der Klick, werden alle Kameras probiert und gemeinsam gemeldet."""
import shutil
from pathlib import Path

import numpy as np
import pytest

from openautoscore import calib, config

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def cfg(tmp_path):
    path = tmp_path / "config.toml"
    shutil.copy(ROOT / "packaging/config.default.toml", path)
    return config.load(path)


def _fake_calibrate(auto_ok, click_ok):
    """calibrate-Ersatz: je Kamera (Bild = Kamera-id) gelingt die Automatik oder der Klick oder nicht."""
    def fake(img, label20_xy=None, refined=False, info=None):
        if label20_xy is None and img not in auto_ok:
            raise calib.RotationUnknown("Drehung nicht automatisch erkannt")
        if label20_xy is not None and img not in click_ok:
            raise ValueError("Kalibrierung fehlgeschlagen")
        return np.eye(3)
    return fake


def test_rotation_status_per_camera(cfg, monkeypatch):
    monkeypatch.setattr(config, "calibrate", _fake_calibrate(auto_ok={20}, click_ok={21}))
    cfg.cameras[21].label20 = (1, 2)
    cfg.cameras[22].label20 = (3, 4)
    info = {}
    with pytest.raises(calib.RotationUnknown, match="Rechts"):
        cfg.calibrate_all({i: i for i in cfg.ids}, refined=False, info=info)
    assert {i: r["rotation"] for i, r in info.items()} == {20: "auto", 21: "click", 22: "click_bad"}


def test_missing_click_reports_all_cameras(cfg, monkeypatch):
    monkeypatch.setattr(config, "calibrate", _fake_calibrate(auto_ok=set(), click_ok=set()))
    info = {}
    with pytest.raises(calib.RotationUnknown) as e:
        cfg.calibrate_all({i: i for i in cfg.ids}, refined=False, info=info)
    assert all(c.name in str(e.value) for c in cfg.cameras.values())
    assert {r["rotation"] for r in info.values()} == {"missing"}


def test_other_errors_still_stop(cfg, monkeypatch):
    def broken(img, label20_xy=None, refined=False, info=None):
        raise ValueError("Kalibrierung fehlgeschlagen, gruene Bloecke: 12 Bloecke")
    monkeypatch.setattr(config, "calibrate", broken)
    with pytest.raises(ValueError, match="gruene Bloecke") as e:
        cfg.calibrate_all({i: i for i in cfg.ids}, refined=False)
    assert not isinstance(e.value, calib.RotationUnknown)
