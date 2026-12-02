import asyncio
import time
from collections.abc import AsyncIterator

import numpy as np
from faster_whisper import WhisperModel

from companion.config import SttConfig
from companion.ears.base import Transcript
from companion.ears.endpoint import EndOfSpeech


class WhisperSpeechToText:
    def __init__(self, config: SttConfig):
        self.config = config
        # Loading takes a few seconds (and downloads the model the first time),
        # so do it once here, not on every transcribe
        self.model = WhisperModel(
            config.model,
            device="cpu",
            compute_type=config.compute_type,
            cpu_threads=config.threads,
        )

    async def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        # Whisper keeps the CPU busy for a second or so: run it on a worker thread
        return await asyncio.to_thread(self._transcribe_blocking, samples, sample_rate)

    def _transcribe_blocking(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        if sample_rate != 16000:
            raise ValueError(f"Whisper needs 16000 Hz audio, got {sample_rate}")

        start = time.perf_counter()
        audio = samples.astype(np.float32) / 32768.0
        language = None if self.config.language == "auto" else self.config.language
        segments, info = self.model.transcribe(
            audio,
            language=language,
            beam_size=self.config.beam_size,
            vad_filter=True,
            hotwords=" ".join(self.config.hint_words) or None,
        )
        text = " ".join(segment.text.strip() for segment in segments)
        return Transcript(text=text, language=info.language, seconds=time.perf_counter() - start)
    async def listen(self, frames: AsyncIterator[np.ndarray], sample_rate: int,
                     start_timeout_s: float | None = None) -> Transcript:
        # Whisper can't stream: collect frames until the speaker stops, then transcribe
        detector = EndOfSpeech(self.config, sample_rate, start_timeout_s)
        chunks: list[np.ndarray] = []
        stopped_at = time.perf_counter()
        async for frame in frames:
            chunks.append(frame)
            done = detector.update(frame)
            if detector.speaking:
                stopped_at = time.perf_counter()
            if done:
                break

        audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.int16)
        audio_seconds = len(audio) / sample_rate
        if not detector.heard_speech:
            return Transcript(text="", language="", seconds=0.0, audio_seconds=audio_seconds)

        result = await self.transcribe(audio, sample_rate)
        result.seconds = time.perf_counter() - stopped_at
        result.audio_seconds = audio_seconds
        return result
