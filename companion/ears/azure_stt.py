import asyncio
import os
import time

import azure.cognitiveservices.speech as speechsdk
import numpy as np

from companion.config import SttConfig
from companion.ears.base import Transcript

# Our short language codes <-> Azure's locale names
LOCALES = {"auto": ["en-AU", "fil-PH"], "en": ["en-AU"], "tl": ["fil-PH"]}
SHORT_CODE = {"en-AU": "en", "fil-PH": "tl"}


class AzureSpeechToText:
    def __init__(self, config: SttConfig):
        key = os.environ.get("AZURE_SPEECH_KEY")
        region = os.environ.get("AZURE_SPEECH_REGION")
        if not key or not region:
            raise RuntimeError("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION in .env")
        self.speech_config = speechsdk.SpeechConfig(subscription=key, region=region)
        self.locales = LOCALES[config.language]
        self.hint_words = config.hint_words

    async def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        # The SDK call waits on the network: run it on a worker thread
        return await asyncio.to_thread(self._transcribe_blocking, samples, sample_rate)

    def _transcribe_blocking(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        start = time.perf_counter()

        # Hand our numpy samples to the SDK as a stream of 16-bit mono audio
        audio_format = speechsdk.audio.AudioStreamFormat(
            samples_per_second=sample_rate, bits_per_sample=16, channels=1
        )
        stream = speechsdk.audio.PushAudioInputStream(stream_format=audio_format)
        stream.write(samples.astype(np.int16).tobytes())
        stream.close()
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
        for word in self.hint_words:
            phrases.addPhrase(word)

        result = recognizer.recognize_once()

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
            seconds=time.perf_counter() - start,
        )
