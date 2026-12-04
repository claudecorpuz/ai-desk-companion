import asyncio
import os
import time
from collections.abc import AsyncIterator

import azure.cognitiveservices.speech as speechsdk
import numpy as np

from companion.config import SttConfig
from companion.ears.base import Transcript
from companion.ears.endpoint import EndOfSpeech

# Our short language codes <-> Azure's locale names
LOCALES = {"auto": ["en-AU", "fil-PH"], "en": ["en-AU"], "tl": ["fil-PH"]}
SHORT_CODE = {"en-AU": "en", "fil-PH": "tl"}


class AzureSpeechToText:
    def __init__(self, config: SttConfig):
        key = os.environ.get("AZURE_SPEECH_KEY")
        region = os.environ.get("AZURE_SPEECH_REGION")
        if not key or not region:
            raise RuntimeError("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION in .env")
        self.config = config
        self.locales = LOCALES[config.language]
        self.speech_config = speechsdk.SpeechConfig(subscription=key, region=region)
        # How much quiet after talking means "done", and how long to wait for a first word
        self.speech_config.set_property(
            speechsdk.PropertyId.Speech_SegmentationSilenceTimeoutMs, str(config.end_silence_ms)
        )
        self.speech_config.set_property(
            speechsdk.PropertyId.SpeechServiceConnection_InitialSilenceTimeoutMs,
            str(int(config.start_timeout_s * 1000)),
        )

    def _make_recognizer(self, sample_rate: int):
        """A recognizer that reads 16-bit mono audio from a stream we push into."""
        audio_format = speechsdk.audio.AudioStreamFormat(
            samples_per_second=sample_rate, bits_per_sample=16, channels=1
        )
        stream = speechsdk.audio.PushAudioInputStream(stream_format=audio_format)
        audio_config = speechsdk.audio.AudioConfig(stream=stream)

        if len(self.locales) > 1:
            # Let Azure choose, but only between our languages
            auto = speechsdk.languageconfig.AutoDetectSourceLanguageConfig(languages=self.locales)
            recognizer = speechsdk.SpeechRecognizer(
                speech_config=self.speech_config,
                auto_detect_source_language_config=auto,
                audio_config=audio_config,
            )
        else:
            recognizer = speechsdk.SpeechRecognizer(
                speech_config=self.speech_config,
                language=self.locales[0],
                audio_config=audio_config,
            )

        # Hint words: names Azure wouldn't otherwise expect
        phrases = speechsdk.PhraseListGrammar.from_recognizer(recognizer)
        for word in self.config.hint_words:
            phrases.addPhrase(word)
        return stream, recognizer

    def _to_transcript(self, result, seconds: float, audio_seconds: float) -> Transcript:
        if result.reason == speechsdk.ResultReason.Canceled:
            details = result.cancellation_details
            raise RuntimeError(f"Azure Speech failed: {details.reason} {details.error_details}")

        text = result.text if result.reason == speechsdk.ResultReason.RecognizedSpeech else ""
        if len(self.locales) > 1 and text:
            locale = speechsdk.AutoDetectSourceLanguageResult(result).language
        else:
            locale = self.locales[0]
        return Transcript(
            text=text,
            language=SHORT_CODE.get(locale, locale),
            seconds=seconds,
            audio_seconds=audio_seconds,
        )

    async def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        # The SDK call waits on the network: run it on a worker thread
        return await asyncio.to_thread(self._transcribe_blocking, samples, sample_rate)

    def _transcribe_blocking(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        start = time.perf_counter()
        stream, recognizer = self._make_recognizer(sample_rate)
        stream.write(samples.astype(np.int16).tobytes())
        stream.close()
        result = recognizer.recognize_once()
        return self._to_transcript(
            result, time.perf_counter() - start, len(samples) / sample_rate
        )

    async def listen(self, frames: AsyncIterator[np.ndarray], sample_rate: int,
                     start_timeout_s: float | None = None) -> Transcript:
        loop = asyncio.get_running_loop()
        stream, recognizer = self._make_recognizer(sample_rate)

        # Azure tells us (on its own thread) when you've finished: set an asyncio Event
        finished = asyncio.Event()

        def on_finished(evt) -> None:
            loop.call_soon_threadsafe(finished.set)

        recognizer.speech_end_detected.connect(on_finished)
        recognizer.recognized.connect(on_finished)
        recognizer.canceled.connect(on_finished)

        # Start recognising one utterance; it reads whatever we push into the stream
        future = recognizer.recognize_once_async()

        # Our own detector only enforces max_seconds / "nobody spoke" and timestamps
        # your last loud frame, so we can measure the delay you actually feel
        detector = EndOfSpeech(self.config, sample_rate, start_timeout_s)
        stopped_at = time.perf_counter()
        pushed = 0
        async for frame in frames:
            stream.write(frame.astype(np.int16).tobytes())
            pushed += len(frame)
            local_done = detector.update(frame)
            if detector.speaking:
                stopped_at = time.perf_counter()
            if finished.is_set():
                break
            if detector.elapsed_ms >= detector.max_ms:
                break
            if local_done and not detector.heard_speech:
                break
        stream.close()  # no more audio: Azure finishes up

        result = await asyncio.to_thread(future.get)
        transcript = self._to_transcript(result, time.perf_counter() - stopped_at, pushed / sample_rate)
        if not transcript.text:
            loud = "something loud" if detector.heard_speech else "nothing loud enough"
            transcript.note = f"mic heard {loud}; Azure said {result.reason.name}"
            if result.reason == speechsdk.ResultReason.NoMatch:
                transcript.note += f" ({result.no_match_details.reason.name})"
        return transcript
