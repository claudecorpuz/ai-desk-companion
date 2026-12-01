import re
from dataclasses import dataclass

# ^ start of text, \[ a literal "[", (\w+) captures a word, \] a literal "]"
TAG_PATTERN = re.compile(r"^\s*\[(ignore|mood:(\w+)\s+lang:(\w+))\]\s*")


@dataclass
class ReplyTag:
    mood: str
    lang: str
    ignore: bool = False


def parse_tag(text: str, moods: list[str], langs: list[str]) -> tuple[ReplyTag, str]:
    """Split '[mood:x lang:y] words' into (tag, words). Never raises."""
    default = ReplyTag(mood=moods[0], lang=langs[0])

    match = TAG_PATTERN.match(text)
    if match is None:
        return default, text.lstrip()          # no tag: speak it anyway
    if match.group(1) == "ignore":
        return ReplyTag(moods[0], langs[0], ignore=True), ""

    mood, lang = match.group(2), match.group(3)
    tag = ReplyTag(
        mood=mood if mood in moods else default.mood,
        lang=lang if lang in langs else default.lang,
    )
    return tag, text[match.end():]


class TagSplitter:
    """Feed streamed pieces in; get the tag once, then the words."""

    def __init__(self, moods: list[str], langs: list[str]):
        self._moods = moods
        self._langs = langs
        self._buffer = ""
        self.tag: ReplyTag | None = None
        self._spoke = False      # has any real text been returned yet?

    def feed(self, piece: str) -> str:
        """Returns text ready to show or speak ('' while waiting for the tag)."""
        if self.tag is not None:
            if not self._spoke:
                piece = piece.lstrip()        # no leading space on the first words
                self._spoke = piece != ""
            return piece

        self._buffer += piece
        start = self._buffer.lstrip()
        tag_may_be_coming = start.startswith("[") or start == ""
        if tag_may_be_coming and "]" not in self._buffer and len(self._buffer) < 40:
            return ""                          # keep waiting

        self.tag, words = parse_tag(self._buffer, self._moods, self._langs)
        self._spoke = words != ""
        return words

    def finish(self) -> str:
        """Call when the stream ends, in case the reply was tiny."""
        if self.tag is None:
            self.tag, words = parse_tag(self._buffer, self._moods, self._langs)
            return words
        return ""