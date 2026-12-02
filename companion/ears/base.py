from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class Transcript:
    text: str        # what was said, e.g. "what time is it"
    language: str    # detected language code, e.g. "en" or "tl"
    seconds: float   # how long transcribing took, for the benchmark and health page


class SpeechToText(Protocol):
    async def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        """Turn mono 16-bit audio (from AudioIn) into text."""
        ...