from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class Speech:
    samples: np.ndarray  # mono 16-bit audio, ready for AudioOut.play()
    sample_rate: int     # e.g. 22050 for most Piper voices
    seconds: float       # how long making it took, for the health page


class TextToSpeech(Protocol):
    async def synthesize(self, text: str) -> Speech:
        """Turn text into Inday's voice. Doesn't play it: AudioOut does that."""
        ...
