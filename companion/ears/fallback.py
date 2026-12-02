from collections.abc import AsyncIterator, Callable

import numpy as np

from companion.ears.base import SpeechToText, Transcript


class FallbackSpeechToText:
    """Use the main engine; if it fails (no internet, quota used up), use the backup.

    The backup is only built the first time it's needed, so a healthy Inday
    never pays its loading time or memory.
    """

    def __init__(self, primary: SpeechToText, make_backup: Callable[[], SpeechToText]):
        self.primary = primary
        self.make_backup = make_backup
        self.backup: SpeechToText | None = None

    def _get_backup(self) -> SpeechToText:
        if self.backup is None:
            self.backup = self.make_backup()
        return self.backup

    async def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        try:
            return await self.primary.transcribe(samples, sample_rate)
        except Exception as error:
            print(f"[ears] main engine failed ({error}); using the backup")
            return await self._get_backup().transcribe(samples, sample_rate)

    async def listen(self, frames: AsyncIterator[np.ndarray], sample_rate: int,
                     start_timeout_s: float | None = None) -> Transcript:
        # Remember every frame the main engine saw, so the backup can hear them too
        seen: list[np.ndarray] = []

        async def recording() -> AsyncIterator[np.ndarray]:
            async for frame in frames:
                seen.append(frame)
                yield frame

        try:
            return await self.primary.listen(recording(), sample_rate, start_timeout_s)
        except Exception as error:
            print(f"[ears] main engine failed ({error}); using the backup")

        async def replay() -> AsyncIterator[np.ndarray]:
            # First what was already said, then carry on with the live mic
            for frame in seen:
                yield frame
            async for frame in frames:
                yield frame

        return await self._get_backup().listen(replay(), sample_rate, start_timeout_s)
