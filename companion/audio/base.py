from collections.abc import AsyncIterator
from typing import Protocol

import numpy as np


class AudioIn(Protocol):
    def aclosing(frames(self)) -> AsyncIterator[np.ndarray]:
        """Stream mic audio as mono 16-bit chunks of frame_ms each.

        Runs until the caller stops looping (break), which also closes the mic.
        """
        ...


class AudioOut(Protocol):
    async def play(self, samples: np.ndarray, sample_rate: int) -> None:
        """Play mono 16-bit audio, applying the volume, and return when it's done."""
        ...