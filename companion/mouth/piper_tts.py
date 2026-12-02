import asyncio
import time

import numpy as np
from piper import PiperVoice
from piper.config import SynthesisConfig
from piper.download_voices import download_voice

from companion.config import TtsConfig
from companion.mouth.base import Speech


class PiperTextToSpeech:
    def __init__(self, config: TtsConfig):
        model = config.voices_dir / f"{config.piper_voice}.onnx"
        if not model.exists():
            # Voices are downloaded once (about 60 MB each) into the git-ignored data folder
            config.voices_dir.mkdir(parents=True, exist_ok=True)
            download_voice(config.piper_voice, config.voices_dir)
        self.voice = PiperVoice.load(model)
        # length_scale stretches time: 1.25 = slower. Our "speed" is the friendlier inverse.
        self.settings = SynthesisConfig(length_scale=1 / config.speed)

    async def synthesize(self, text: str, lang: str = "en") -> Speech:
        # Piper keeps the CPU busy for a moment: run it on a worker thread
        return await asyncio.to_thread(self._synthesize_blocking, text)

    def _synthesize_blocking(self, text: str) -> Speech:
        start = time.perf_counter()
        chunks = list(self.voice.synthesize(text, syn_config=self.settings))
        if not chunks:
            return Speech(np.zeros(0, dtype=np.int16), 16000, 0.0)
        samples = np.concatenate([chunk.audio_int16_array for chunk in chunks])
        return Speech(samples, chunks[0].sample_rate, time.perf_counter() - start)
