from collections.abc import AsyncIterator
from typing import Protocol

import numpy as np


class WakeWord(Protocol):
    async def wait(self, frames: AsyncIterator[np.ndarray]) -> float:
        """Take live mic frames until the wake word is heard; return how sure it was (0-1).

        Everything runs on the device: no audio leaves it while waiting. The frames
        after the wake word stay in the iterator, ready for SpeechToText.listen().
        """
        ...
