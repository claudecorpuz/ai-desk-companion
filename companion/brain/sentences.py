import re

# A sentence ends at . ! ? or … followed by a space. (?<=...) is a "lookbehind":
# split at the space, but keep the punctuation with the sentence.
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


class SentenceSplitter:
    """Feed streamed text in; get whole sentences out as soon as they're complete.

    Lets Inday start speaking her first sentence while the brain is still
    writing the rest.
    """

    def __init__(self):
        self._buffer = ""

    def feed(self, text: str) -> list[str]:
        self._buffer += text
        parts = SENTENCE_END.split(self._buffer)
        self._buffer = parts.pop()  # the last part may still be mid-sentence
        return [p.strip() for p in parts if p.strip()]

    def finish(self) -> list[str]:
        """Call when the stream ends: whatever is left is the last sentence."""
        rest, self._buffer = self._buffer.strip(), ""
        return [rest] if rest else []
