import asyncio
from collections.abc import AsyncIterator

import numpy as np

from companion.audio.samples import frame_samples


class FileAudioIn:
    """A pretend mic: plays saved samples as frames, like AudioIn, then silence.

    With realtime=True it waits frame_ms between frames, exactly like a real mic,
    so streaming code behaves as it would live. Useful for tests and for trying
    things on a machine without a microphone.
    """

    def __init__(self, samples: np.ndarray, sample_rate: int, frame_ms: int,
                 realtime: bool = True, tail_silence_s: float = 3.0):
        self.samples = samples
        self.frame_size = frame_samples(sample_rate, frame_ms)
        self.frame_s = frame_ms / 1000
        self.realtime = realtime
        silence = np.zeros(int(tail_silence_s * sample_rate), dtype=np.int16)
        self.audio = np.concatenate([samples.astype(np.int16), silence])

    async def frames(self) -> AsyncIterator[np.ndarray]:
        for start in range(0, len(self.audio) - self.frame_size + 1, self.frame_size):
            if self.realtime:
                await asyncio.sleep(self.frame_s)
            yield self.audio[start:start + self.frame_size]
