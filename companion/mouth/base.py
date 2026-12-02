from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class Speech:
    samples: np.ndarray  # mono 16-bit audio, ready for AudioOut.play()
    sample_rate: int     # e.g. 22050 for most Piper voices
    seconds: float       # how long making it took, for the health page


class TextToSpeech(Protocol):
    async def synthesize(self, text: str, lang: str = "en") -> Speech:
        """Turn text into Inday's voice. Doesn't play it: AudioOut does that.

        lang is the brain's tag for the sentence (en / tl / taglish), so a router
        can choose the right voice.
        """
        ...
