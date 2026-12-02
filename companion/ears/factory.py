from companion.config import SttConfig
from companion.ears.base import SpeechToText


def make_stt(config: SttConfig) -> SpeechToText:
    """Build the speech-to-text engine named in config.

    Each engine is imported only when chosen, so a device only needs the
    packages for the engine it actually uses. Azure gets a local Whisper
    backup unless stt.fallback_model is turned off. The backup is English-only:
    small local models can't do Tagalog well (see the benchmark in CLAUDE.md).
    """
    if config.engine == "azure":
        from companion.ears.azure_stt import AzureSpeechToText

        azure = AzureSpeechToText(config)
        if config.fallback_model is None:
            return azure

        from companion.ears.fallback import FallbackSpeechToText

        backup_config = config.model_copy(
            update={"engine": "faster_whisper", "model": config.fallback_model, "language": "en"}
        )
        return FallbackSpeechToText(azure, lambda: _make_whisper(backup_config))

    return _make_whisper(config)


def _make_whisper(config: SttConfig) -> SpeechToText:
    from companion.ears.whisper_stt import WhisperSpeechToText

    return WhisperSpeechToText(config)
