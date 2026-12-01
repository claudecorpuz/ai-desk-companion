import pytest

from companion.brain.reply import TagSplitter, parse_tag

MOODS = ["neutral", "happy", "sad"]
LANGS = ["en", "tl", "taglish"]


def run_splitter(pieces: list[str]):
    s = TagSplitter(MOODS, LANGS)
    text = "".join(s.feed(p) for p in pieces) + s.finish()
    return s.tag, text


@pytest.mark.parametrize("pieces", [
    ["[mood:happy lang:en] Hi Claude!"],             # all at once
    ["[mood:happy lang:en] Hi", " Claude", "!"],     # the HiClaude bug
    ["[mood:happy lang:en]", " Hi", " Claude!"],     # the double-space bug
    ["[mood:ha", "ppy lang:en] Hi Cl", "aude!"],     # tag split in half
])
def test_splitter_keeps_spaces_however_the_stream_splits(pieces):
    tag, text = run_splitter(pieces)
    assert tag.mood == "happy"
    assert text == "Hi Claude!"


def test_ignore():
    tag, text = run_splitter(["[ign", "ore]"])
    assert tag.ignore
    assert text == ""


def test_no_tag_is_spoken_anyway():
    tag, text = run_splitter(["Just", " words"])
    assert (tag.mood, tag.lang, text) == ("neutral", "en", "Just words")


def test_unknown_mood_falls_back_to_first_in_config():
    tag, _ = parse_tag("[mood:grumpy lang:tl] Hmph.", MOODS, LANGS)
    assert (tag.mood, tag.lang) == ("neutral", "tl")
