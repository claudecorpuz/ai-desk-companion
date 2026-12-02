from companion.config import SttConfig
from companion.ears.base import SpeechToText


def make_stt(config: SttConfig) -> SpeechToText:
    """Build the speech-to-text engine named in config.

    Each engine is imported only when chosen, so a device only needs the
    packages for the engine it actually uses.
    """
    if config.engine == "azure":
        from companion.ears.azure_stt import AzureSpeechToText

        return AzureSpeechToText(config)

    from companion.ears.whisper_stt import WhisperSpeechToText

    return WhisperSpeechToText(config)
