import asyncio

import numpy as np

from companion.audio.file_audio import FileAudioIn
from companion.config import SttConfig
from companion.ears.base import Transcript
from companion.ears.endpoint import EndOfSpeech, loudness
from companion.ears.fallback import FallbackSpeechToText

RATE = 16000
FRAME = 1280  # 80 ms


def frames(*parts: tuple[str, int]) -> list[np.ndarray]:
    """e.g. frames(("quiet", 3), ("loud", 5)) -> 3 silent frames then 5 loud ones."""
    out = []
    for kind, count in parts:
        level = 3000 if kind == "loud" else 0
        out += [np.full(FRAME, level, dtype=np.int16) for _ in range(count)]
    return out


def run_detector(config: SttConfig, frame_list: list[np.ndarray]) -> tuple[int, EndOfSpeech]:
    """Feed frames until the detector says done; return how many it took."""
    detector = EndOfSpeech(config, RATE)
    for i, frame in enumerate(frame_list, start=1):
        if detector.update(frame):
            return i, detector
    return -1, detector


def test_loudness():
    assert loudness(np.zeros(FRAME, dtype=np.int16)) == 0
    assert loudness(np.full(FRAME, 3000, dtype=np.int16)) == 3000


def test_stops_after_quiet_following_speech():
    config = SttConfig(end_silence_ms=800)
    # 800 ms of quiet = 10 frames of 80 ms
    count, detector = run_detector(config, frames(("quiet", 2), ("loud", 5), ("quiet", 20)))
    assert detector.heard_speech
    assert count == 2 + 5 + 10


def test_gives_up_when_nobody_speaks():
    config = SttConfig(start_timeout_s=1)
    count, detector = run_detector(config, frames(("quiet", 100)))
    assert not detector.heard_speech
    assert count == 13  # 13 x 80 ms = 1040 ms, the first frame past 1 s


def test_stops_at_max_length():
    config = SttConfig(max_seconds=2)
    count, _ = run_detector(config, frames(("loud", 100)))
    assert count == 25  # 25 x 80 ms = 2 s


def test_file_audio_in_adds_silence_and_keeps_frame_size():
    samples = np.ones(FRAME * 3, dtype=np.int16)
    mic = FileAudioIn(samples, RATE, 80, realtime=False, tail_silence_s=0.16)

    async def collect():
        return [f async for f in mic.frames()]

    got = asyncio.run(collect())
    assert len(got) == 5  # 3 frames of audio + 2 frames of silence
    assert all(len(f) == FRAME for f in got)


class BrokenEngine:
    """Hears two frames, then fails like Azure without internet."""

    async def listen(self, frame_iter, sample_rate, start_timeout_s=None):
        count = 0
        async for _ in frame_iter:
            count += 1
            if count == 2:
                raise RuntimeError("no internet")


class CountingEngine:
    async def listen(self, frame_iter, sample_rate, start_timeout_s=None):
        heard = [f async for f in frame_iter]
        return Transcript(text=f"{len(heard)} frames", language="en", seconds=0.0)


def test_backup_hears_everything_including_frames_the_main_engine_saw():
    async def mic():
        for frame in frames(("loud", 5)):
            yield frame

    stt = FallbackSpeechToText(BrokenEngine(), CountingEngine)
    result = asyncio.run(stt.listen(mic(), RATE))
    assert result.text == "5 frames"


def test_backup_is_only_built_when_needed():
    built = []

    def make_backup():
        built.append(True)
        return CountingEngine()

    async def mic():
        for frame in frames(("loud", 3)):
            yield frame

    stt = FallbackSpeechToText(CountingEngine(), make_backup)
    asyncio.run(stt.listen(mic(), RATE))
    assert built == []


def test_single_loud_frames_are_not_speech():
    # Spikes (a click, the fan) never two frames in a row: no speech, so give up
    config = SttConfig(start_timeout_s=1)
    spikes = frames(("loud", 1), ("quiet", 1)) * 10
    count, detector = run_detector(config, spikes)
    assert not detector.heard_speech


def test_a_spike_after_talking_does_not_restart_the_wait():
    config = SttConfig(end_silence_ms=800)
    talk_then_spike = frames(("loud", 5), ("quiet", 4), ("loud", 1), ("quiet", 20))
    count, _ = run_detector(config, talk_then_spike)
    assert count == 5 + 10  # done 800 ms after the words, spike ignored


def test_wake_model_can_be_a_name_or_a_file():
    from companion.ears.openwakeword_wake import is_model_file

    assert not is_model_file("hey_jarvis")
    assert is_model_file("data/wakeword/hey_inday.onnx")


def test_missing_wake_model_file_gives_a_clear_error(tmp_path):
    import pytest

    from companion.config import WakeConfig
    from companion.ears.openwakeword_wake import OpenWakeWord

    with pytest.raises(FileNotFoundError, match="not found"):
        OpenWakeWord(WakeConfig(model=str(tmp_path / "nope.onnx")))
