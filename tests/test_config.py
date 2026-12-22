"""config.set_label20: ersetzt nur label20 der gewuenschten Kamera, Kommentare und Rest bleiben."""
import shutil
from pathlib import Path

import pytest

from openautoscore import config

ROOT = Path(__file__).resolve().parent.parent


def test_set_label20_changes_only_that_camera(tmp_path):
    path = tmp_path / "config.toml"
    shutil.copy(ROOT / "config.toml", path)
    before = path.read_text().splitlines()
    cfg = config.load(path)
    old = {i: cam.label20 for i, cam in cfg.cameras.items()}

    cfg.set_label20(21, (100.4, 200.6))

    after = path.read_text().splitlines()
    changed = [(a, b) for a, b in zip(before, after) if a != b]
    assert len(before) == len(after) and len(changed) == 1
    assert changed[0][1] == "label20 = [100, 201]"
    reloaded = config.load(path)
    assert reloaded.cameras[21].label20 == (100, 201)
    assert reloaded.cameras[20].label20 == old[20] and reloaded.cameras[22].label20 == old[22]


def test_set_label20_unknown_camera(tmp_path):
    path = tmp_path / "config.toml"
    shutil.copy(ROOT / "config.toml", path)
    with pytest.raises(KeyError):
        config.load(path).set_label20(99, (1, 1))


def test_set_device_swaps_with_other_camera(tmp_path):
    path = tmp_path / "config.toml"
    shutil.copy(ROOT / "config.toml", path)
    cfg = config.load(path)
    dev20, dev21, dev22 = (cfg.cameras[i].device for i in (20, 21, 22))
    old = {i: cfg.cameras[i].label20 for i in (20, 21, 22)}

    assert cfg.set_device(20, dev21) == [20, 21]  # Geraet gehoert Kamera 21: tauschen

    reloaded = config.load(path)
    assert [reloaded.cameras[i].device for i in (20, 21, 22)] == [dev21, dev20, dev22]
    # label20 gehoert zur physischen Kamera und wandert mit; Kamera 22 bleibt unberuehrt
    assert (reloaded.cameras[20].label20, reloaded.cameras[21].label20) == (old[21], old[20])
    assert reloaded.cameras[22].label20 == old[22]
    assert cfg.set_device(20, dev21) == []


def test_set_device_new_device(tmp_path):
    path = tmp_path / "config.toml"
    shutil.copy(ROOT / "config.toml", path)
    cfg = config.load(path)
    assert cfg.set_device(22, "/dev/v4l/by-path/neu-video-index0") == [22]
    assert config.load(path).cameras[22].device == "/dev/v4l/by-path/neu-video-index0"
