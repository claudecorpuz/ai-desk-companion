import asyncio

import numpy as np

from companion.mouth.base import Speech
from companion.mouth.router import VoiceRouter


class NamedVoice:
    def __init__(self, fail=False):
        self.fail, self.said = fail, []

    async def synthesize(self, text, lang="en"):
        if self.fail:
            raise RuntimeError("no internet")
        self.said.append(text)
        return Speech(np.zeros(1, dtype=np.int16), 16000, 0.0)


ROUTES = {"en": "piper", "tl": "azure", "taglish": "azure"}


def test_router_picks_the_voice_by_language():
    piper, azure = NamedVoice(), NamedVoice()
    router = VoiceRouter({"piper": piper, "azure": azure}, ROUTES, "piper", report=lambda m: None)
    asyncio.run(router.synthesize("Hello", "en"))
    asyncio.run(router.synthesize("Kumusta", "tl"))
    asyncio.run(router.synthesize("Uy, tapos na?", "taglish"))
    assert piper.said == ["Hello"]
    assert azure.said == ["Kumusta", "Uy, tapos na?"]


def test_router_falls_back_when_azure_fails():
    piper, azure = NamedVoice(), NamedVoice(fail=True)
    messages = []
    router = VoiceRouter({"piper": piper, "azure": azure}, ROUTES, "piper", report=messages.append)
    asyncio.run(router.synthesize("Kumusta", "tl"))
    assert piper.said == ["Kumusta"]
    assert "azure voice failed" in messages[0]


def test_unknown_language_uses_the_backup():
    piper, azure = NamedVoice(), NamedVoice()
    router = VoiceRouter({"piper": piper, "azure": azure}, ROUTES, "piper", report=lambda m: None)
    asyncio.run(router.synthesize("Bonjour", "fr"))
    assert piper.said == ["Bonjour"]


def test_azure_ssml_escapes_text_and_sets_voice():
    from companion.config import TtsConfig
    from companion.mouth.azure_tts import AzureTextToSpeech

    tts = AzureTextToSpeech.__new__(AzureTextToSpeech)  # skip __init__ (no keys needed)
    tts.voice, tts.locale, tts.speed, tts.pitch = "fil-PH-AngeloNeural", "fil-PH", 0.97, -6
    ssml = tts._ssml("Fish & chips <yum>")
    assert 'name="fil-PH-AngeloNeural"' in ssml and 'xml:lang="fil-PH"' in ssml
    assert 'rate="0.97"' in ssml and 'pitch="-6%"' in ssml
    assert "Fish &amp; chips &lt;yum&gt;" in ssml
    assert TtsConfig().routes["taglish"] == "azure"
