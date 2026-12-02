from collections.abc import AsyncIterator

import numpy as np
from openwakeword.model import Model
from openwakeword.utils import download_models

from companion.config import WakeConfig


class OpenWakeWord:
    def __init__(self, config: WakeConfig):
        # Built-in models are downloaded once (needs internet the first time)
        download_models([config.model])
        # onnx, not tflite: tflite has no build for the Pi's Python 3.13
        self.model = Model(wakeword_models=[config.model], inference_framework="onnx")
        self.threshold = config.threshold

    async def wait(self, frames: AsyncIterator[np.ndarray]) -> float:
        self.model.reset()  # forget audio from before, so an old "hey" can't trigger it
        async for frame in frames:
            # About 1 ms per 80 ms frame on a PC, so it's fine to run it right here
            # instead of on a worker thread
            scores = self.model.predict(frame)
            score = float(max(scores.values()))
            if score >= self.threshold:
                return score
        return 0.0  # the mic stopped before anyone said the wake word
