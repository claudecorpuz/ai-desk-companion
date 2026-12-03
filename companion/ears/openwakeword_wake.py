from collections.abc import AsyncIterator
from pathlib import Path

import numpy as np
from openwakeword.model import Model
from openwakeword.utils import download_models

from companion.config import WakeConfig


def is_model_file(model: str) -> bool:
    """A trained model file (like data/wakeword/hey_july.onnx), not a built-in name."""
    return model.endswith(".onnx")


class OpenWakeWord:
    def __init__(self, config: WakeConfig):
        if is_model_file(config.model):
            if not Path(config.model).exists():
                raise FileNotFoundError(
                    f"Wake word model {config.model} not found. Copy it to this machine "
                    "(data/ isn't in git), or set wake.model back to hey_jarvis."
                )
            # Any non-empty list also fetches the shared feature models every wake word
            # needs (an empty list would download every built-in model). hey_jarvis is
            # small and stays handy as a fallback.
            download_models(["hey_jarvis"])
        else:
            # Built-in models are downloaded once (needs internet the first time)
            download_models([config.model])
        # onnx, not tflite: tflite has no build for the Pi's Python 3.13
        self.model = Model(wakeword_models=[config.model], inference_framework="onnx")
        self.threshold = config.threshold

    def frame_scores(self, samples: np.ndarray, frame_size: int) -> list[float]:
        """Score saved audio frame by frame, like wait() does live (for testing).

        Starts fresh, so one clip can't leak into the next.
        """
        self.model.reset()
        return [
            float(max(self.model.predict(samples[start:start + frame_size]).values()))
            for start in range(0, len(samples) - frame_size + 1, frame_size)
        ]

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
