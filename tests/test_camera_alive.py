"""Kameraausfall im Live-Betrieb: Eine Kamera gilt als ausgefallen, wenn ihr letztes gutes Bild zu alt ist
(auch wenn read() im Treiber haengt) oder der Lesethread nicht mehr laeuft."""
import time

from openautoscore import service
from openautoscore.service import Service


class FakeThread:
    def __init__(self, alive=True):
        self.alive = alive

    def is_alive(self):
        return self.alive


def make(source="live", alive=True):
    s = object.__new__(Service)
    s.source, s.thread, s.health = source, FakeThread(alive), {}
    s.pipeline_start = time.monotonic()
    return s


def test_schonfrist_nach_start():
    assert make().camera_alive(20)


def test_frisches_bild_lebt_altes_nicht():
    s = make()
    s.health = {20: time.monotonic(), 21: time.monotonic() - service.CAMERA_STALE_S - 1}
    assert s.camera_alive(20)
    assert not s.camera_alive(21)


def test_ohne_bild_nach_schonfrist_ausgefallen():
    s = make()
    s.pipeline_start = time.monotonic() - service.CAMERA_STALE_S - 1
    assert not s.camera_alive(22)


def test_thread_beendet():
    assert not make(alive=False).camera_alive(20)


def test_replay_immer_ok():
    assert make(source="replay", alive=False).camera_alive(20)
