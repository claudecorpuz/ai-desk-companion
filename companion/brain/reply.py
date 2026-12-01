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
        return default, text.strip()          # no tag: speak it anyway
    if match.group(1) == "ignore":
        return ReplyTag(moods[0], langs[0], ignore=True), ""

    mood, lang = match.group(2), match.group(3)
    tag = ReplyTag(
        mood=mood if mood in moods else default.mood,
        lang=lang if lang in langs else default.lang,
    )
    return tag, text[match.end():].strip()