from collections.abc import Callable

from companion.mouth.base import Speech, TextToSpeech


class VoiceRouter:
    """Pick a voice for each sentence by its language tag (en / tl / taglish).

    If the chosen voice fails (no internet, quota used up), the backup voice
    says it instead, so Inday never goes silent.
    """

    def __init__(self, voices: dict[str, TextToSpeech], routes: dict[str, str],
                 backup: str, report: Callable[[str], None] = print):
        self.voices = voices    # e.g. {"piper": PiperTextToSpeech, "azure": AzureTextToSpeech}
        self.routes = routes    # e.g. {"en": "piper", "tl": "azure", "taglish": "azure"}
        self.backup = backup    # e.g. "piper"
        self.report = report

    async def synthesize(self, text: str, lang: str = "en") -> Speech:
        name = self.routes.get(lang, self.backup)
        try:
            return await self.voices[name].synthesize(text, lang)
        except Exception as error:
            if name == self.backup:
                raise
            self.report(f"[mouth] {name} voice failed ({error}); using {self.backup}")
            return await self.voices[self.backup].synthesize(text, lang)
