"""dart_detected: Detection-Check, solange kein Match zaehlt (Menue/Idle)."""
from .conftest import segment, start_x01


def test_idle_reports_every_dart_once(runner, board):
    board.wirf("T20", "S5", "D16")  # idle: match_finished
    detected = board.of_type("dart_detected")
    assert [m["segment"]["name"] for m in detected] == ["T20", "S5", "D16"]
    assert len({m["id"] for m in detected}) == 3
    board.takeout()
    board.reset()
    board.wirf("S1")
    assert len(board.of_type("dart_detected")) == 4


def test_no_dart_detected_during_active_match(runner, board):
    start_x01(runner)
    board.wirf("T20")
    assert board.of_type("dart_detected") == []
    assert runner.snapshot()["current_throws"][0]["segment"]["name"] == "T20"


def test_correction_of_last_dart_is_reported_again(runner, board):
    board.wirf("T20")
    board.throws[-1] = {"segment": segment("S20")}  # weitere Kamera: Dart corrected
    board._send("Throw")
    board._send("Throw")  # unveraendert: keine Doppelmeldung
    detected = board.of_type("dart_detected")
    assert [m["segment"]["name"] for m in detected] == ["T20", "S20"]
    assert detected[0]["id"] != detected[1]["id"]
