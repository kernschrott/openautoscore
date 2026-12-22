"""Debug-Modus: Korrekturen mit `ref` werden protokolliert, wenn der Erkennungsdienst den Modus meldet."""
import asyncio
import json

from backend import debug_log
from .conftest import segment, start_x01


def test_correct_throw_remembers_detected_dart(runner, board):
    start_x01(runner)
    board.throws.append({"segment": segment("T20"), "ref": "2026-10-07T20:00:00_5"})
    board._send("Throw")
    runner.correct_throw(0, "S20", 1, {"x": 0.1, "y": 0.9})
    assert runner.last_correction == {
        "index": 0, "ref": "2026-10-07T20:00:00_5", "detected": "T20", "corrected": "S20", "multiplier": 1,
        "coords": {"x": 0.1, "y": 0.9},
    }
    # ohne Erkennung (manuell in leeren Slot): kein ref
    runner.correct_throw(1, "D16", 2)
    assert runner.last_correction["ref"] is None and runner.last_correction["detected"] is None


def _record(monkeypatch, tmp_path, answer):
    path = tmp_path / "corrections.jsonl"
    monkeypatch.setattr(debug_log, "CORRECTIONS_PATH", path)
    calls = []

    def fake_keep(ref):
        calls.append(ref)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(debug_log, "_keep", fake_keep)
    rec = {"index": 0, "ref": "r1", "detected": "T20", "corrected": "S20", "multiplier": 1, "coords": None}
    asyncio.run(debug_log.record_correction(rec))
    return path, calls


def test_line_written_when_service_has_debug_on(monkeypatch, tmp_path):
    path, calls = _record(monkeypatch, tmp_path, {"ok": True, "debug": True, "kept": ["a.jpg"]})
    assert calls == ["r1"]
    line = json.loads(path.read_text())
    assert line["ref"] == "r1" and line["images"] == ["a.jpg"] and line["corrected"] == "S20"


def test_nothing_written_when_debug_off(monkeypatch, tmp_path):
    path, _ = _record(monkeypatch, tmp_path, {"ok": True, "debug": False, "kept": []})
    assert not path.exists()


def test_service_unreachable_is_harmless(monkeypatch, tmp_path):
    path, _ = _record(monkeypatch, tmp_path, ConnectionRefusedError())
    assert not path.exists()
