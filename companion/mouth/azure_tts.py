import asyncio
import os
import time
from xml.sax.saxutils import escape

import azure.cognitiveservices.speech as speechsdk
import numpy as np

from companion.config import TtsConfig
from companion.mouth.base import Speech

SAMPLE_RATE = 24000


class AzureTextToSpeech:
    def __init__(self, config: TtsConfig):
        key = os.environ.get("AZURE_SPEECH_KEY")
        region = os.environ.get("AZURE_SPEECH_REGION")
        if not key or not region:
            raise RuntimeError("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION in .env")
        speech_config = speechsdk.SpeechConfig(subscription=key, region=region)
        # Raw 16-bit mono samples, so the result drops straight into a numpy array
        speech_config.set_speech_synthesis_output_format(
            speechsdk.SpeechSynthesisOutputFormat.Raw24Khz16BitMonoPcm
        )
        # audio_config=None: give us the audio instead of playing it (AudioOut plays it)
        self.synthesizer = speechsdk.SpeechSynthesizer(speech_config=speech_config, audio_config=None)
        self.voice = config.azure_voice
        self.locale = "-".join(config.azure_voice.split("-")[:2])  # e.g. "fil-PH"
        self.speed = config.speed
        self.pitch = config.azure_pitch

    def _ssml(self, text: str) -> str:
        # SSML is a small XML language for speech: it picks the voice, speed and pitch.
        # escape() turns characters like & and < into XML-safe text.
        # {pitch:+d} always shows the sign: -6 -> "-6", 4 -> "+4" (SSML wants "+4%", not "4%").
        return (
            f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{self.locale}">'
            f'<voice name="{self.voice}"><prosody rate="{self.speed:.2f}" pitch="{self.pitch:+d}%">'
            f'{escape(text)}</prosody></voice>'
            f"</speak>"
        )

    async def synthesize(self, text: str, lang: str = "en") -> Speech:
        # A network call: run it on a worker thread
        return await asyncio.to_thread(self._synthesize_blocking, text)

    def _synthesize_blocking(self, text: str) -> Speech:
        start = time.perf_counter()
        result = self.synthesizer.speak_ssml_async(self._ssml(text)).get()
        if result.reason != speechsdk.ResultReason.SynthesizingAudioCompleted:
            details = result.cancellation_details
            raise RuntimeError(f"Azure voice failed: {details.reason} {details.error_details}")
        samples = np.frombuffer(result.audio_data, dtype=np.int16).copy()
        return Speech(samples, SAMPLE_RATE, time.perf_counter() - start)
