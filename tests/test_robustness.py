"""July shouldn't freeze or flood the screen when a part misbehaves (found on the Pi, 4 Dec 2026)."""
import asyncio
import time

import numpy as np
import pytest


def test_a_stuck_speaker_gives_up_instead_of_freezing(monkeypatch):
    import companion.audio.sounddevice_audio as sda
    from companion.config import AudioConfig

    monkeypatch.setattr(sda, "PLAY_MARGIN_S", 0.1)
    stopped = []
    monkeypatch.setattr(sda.sd, "stop", lambda: stopped.append(True))
    out = sda.SoundDeviceAudioOut(AudioConfig(input_device="Lite", output_device="Lite"))
    monkeypatch.setattr(out, "_play_blocking", lambda samples, rate: time.sleep(1))
    with pytest.raises(RuntimeError, match="didn't finish"):
        asyncio.run(out.play(np.zeros(160, dtype=np.int16), 16000))  # a 0.01 s sound
    assert stopped


class FlakyBus:
    def __init__(self, failures):
        self.failures = failures

    def read_i2c_block_data(self, address, register, length):
        if self.failures:
            self.failures -= 1
            raise OSError(121, "Remote I/O error")
        return [0, 1, 0, 10, 0, 20]


def make_touch(failures):
    from companion.face.cst816s import CST816STouch
    said = []
    touch = CST816STouch.__new__(CST816STouch)  # skip the hardware set-up
    touch._bus, touch.address, touch.report = FlakyBus(failures), 0x15, said.append
    touch._failed_reads, touch._last_failure_report = 0, float("-inf")
    return touch, said


def test_touch_tries_again_when_the_chip_misses_a_read():
    touch, said = make_touch(failures=2)
    assert touch._read_report() == [0, 1, 0, 10, 0, 20]
    assert said == []


def test_touch_reports_a_dead_chip_only_now_and_then():
    touch, said = make_touch(failures=100)
    for _ in range(5):
        assert touch._read_report() is None
    assert len(said) == 1 and "after 3 tries" in said[0]
