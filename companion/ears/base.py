from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class Transcript:
    text: str        # what was said, e.g. "what time is it" ("" if nothing was said)
    language: str    # detected language code, e.g. "en" or "tl"
    seconds: float   # transcribe(): time taken; listen(): delay after you stopped talking
    audio_seconds: float = 0.0  # how much audio was used, for the monthly quota count
    note: str = ""   # when text is empty: why (e.g. nothing loud enough, or what Azure said)


class SpeechToText(Protocol):
    async def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        """Turn a finished recording (mono 16-bit) into text."""
        ...

    async def listen(self, frames: AsyncIterator[np.ndarray], sample_rate: int,
                     start_timeout_s: float | None = None) -> Transcript:
        """Take live mic frames (from AudioIn) until the speaker stops, then return the text.

        Stops after stt.max_seconds at most, or after start_timeout_s (default:
        stt.start_timeout_s) if nobody speaks.
        """
        ...
