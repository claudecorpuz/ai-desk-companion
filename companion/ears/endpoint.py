import numpy as np

from companion.config import SttConfig


def loudness(frame: np.ndarray) -> float:
    """Root-mean-square level of a frame: 0 for silence, a few thousand for speech."""
    return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))


class EndOfSpeech:
    """Decide from loudness alone when someone has finished talking.

    Feed it every frame with update(). It returns True once the speaker has been
    quiet for end_silence_ms after talking, nobody spoke within start_timeout_s,
    or max_seconds has passed.

    A frame only counts as speech when it and the frame before it are both loud
    (160 ms). Words last longer than that; clicks and fan spikes don't.
    """

    def __init__(self, config: SttConfig, sample_rate: int, start_timeout_s: float | None = None):
        self.sample_rate = sample_rate
        self.threshold = config.silence_threshold
        self.end_silence_ms = config.end_silence_ms
        self.start_timeout_ms = (start_timeout_s or config.start_timeout_s) * 1000
        self.max_ms = config.max_seconds * 1000
        self.heard_speech = False
        self.elapsed_ms = 0
        self.quiet_ms = 0
        self.was_loud = False
        self.speaking = False  # did the latest frame count as speech?

    def is_loud(self, frame: np.ndarray) -> bool:
        return loudness(frame) >= self.threshold

    def update(self, frame: np.ndarray) -> bool:
        frame_ms = len(frame) * 1000 / self.sample_rate
        self.elapsed_ms += frame_ms
        loud = self.is_loud(frame)
        self.speaking = loud and self.was_loud
        self.was_loud = loud
        if self.speaking:
            self.heard_speech = True
            self.quiet_ms = 0
        else:
            self.quiet_ms += frame_ms

        if self.elapsed_ms >= self.max_ms:
            return True
        if not self.heard_speech:
            return self.elapsed_ms >= self.start_timeout_ms
        return self.quiet_ms >= self.end_silence_ms
