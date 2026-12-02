from collections.abc import Callable

from companion.config import TtsConfig
from companion.mouth.base import TextToSpeech
from companion.mouth.router import VoiceRouter


def make_tts(config: TtsConfig, report: Callable[[str], None] = print) -> TextToSpeech:
    """Build only the engines the routes use, and a router in front of them."""
    needed = set(config.routes.values()) | {config.backup}
    voices: dict[str, TextToSpeech] = {}
    if "piper" in needed:
        from companion.mouth.piper_tts import PiperTextToSpeech

        voices["piper"] = PiperTextToSpeech(config)
    if "azure" in needed:
        from companion.mouth.azure_tts import AzureTextToSpeech

        voices["azure"] = AzureTextToSpeech(config)
    return VoiceRouter(voices, config.routes, config.backup, report)
