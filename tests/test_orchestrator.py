import asyncio

import numpy as np

from companion.brain.sentences import SentenceSplitter
from companion.config import load_config
from companion.ears.base import Transcript
from companion.events import (EventBus, Problem, ReplyDone, ReplySentence, State,
                              StateChanged, UserSaid)
from companion.mouth.base import Speech
from companion.orchestrator import Orchestrator


# ---- Sentence splitter ----

def test_sentences_come_out_as_soon_as_they_end():
    s = SentenceSplitter()
    assert s.feed("Hi Claude. It's twen") == ["Hi Claude."]
    assert s.feed("ty degrees! Nice") == ["It's twenty degrees!"]
    assert s.finish() == ["Nice"]


def test_decimals_are_not_sentence_ends():
    s = SentenceSplitter()
    assert s.feed("It's 3.5 km away. ") == ["It's 3.5 km away."]


# ---- Event bus ----

def test_bus_delivers_to_subscribers_and_survives_a_broken_one():
    bus = EventBus()
    got = []
    bus.subscribe(UserSaid, lambda e: 1 / 0)  # a broken listener
    bus.subscribe(UserSaid, got.append)
    bus.publish(UserSaid("hello", "en", "wake"))
    assert got[0].text == "hello"


# ---- Orchestrator, with fake parts ----

class FakeMic:
    async def frames(self):
        while True:
            yield np.zeros(1280, dtype=np.int16)
            await asyncio.sleep(0)


class FakeSpeaker:
    def __init__(self):
        self.played = 0

    async def play(self, samples, sample_rate):
        self.played += 1


class FakeWake:
    async def wait(self, frames):
        await anext(frames)
        return 0.9


class FakeEars:
    """Hears each scripted line in turn ("" = nobody spoke)."""

    def __init__(self, lines):
        self.lines = list(lines)
        self.timeouts = []

    async def listen(self, frames, sample_rate, start_timeout_s=None):
        self.timeouts.append(start_timeout_s)
        await anext(frames)
        return Transcript(self.lines.pop(0), "tl", 0.1)


class FakeBrain:
    def __init__(self, replies):
        self.replies = list(replies)
        self.heard = []

    async def think(self, history):
        self.heard.append(history[-1].text)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        for word in reply.split(" "):  # stream it word by word, like the real brain
            yield word + " "


class FakeMouth:
    def __init__(self):
        self.said = []
        self.langs = []

    async def synthesize(self, text, lang="en"):
        self.said.append(text)
        self.langs.append(lang)
        return Speech(np.zeros(10, dtype=np.int16), 22050, 0.0)


def make(lines, replies):
    bus = EventBus()
    events = []
    for kind in (StateChanged, UserSaid, ReplySentence, ReplyDone, Problem):
        bus.subscribe(kind, events.append)
    ears, brain, mouth, speaker = FakeEars(lines), FakeBrain(replies), FakeMouth(), FakeSpeaker()
    orch = Orchestrator(load_config(), bus, FakeMic(), speaker, FakeWake(), ears, brain, mouth)
    return orch, ears, brain, mouth, events


def test_wake_then_reply_then_follow_up_then_back_to_idle():
    orch, ears, brain, mouth, events = make(
        lines=["kumusta", "what's the time", ""],
        replies=["[mood:happy lang:taglish] Okay lang! Ikaw?", "[mood:neutral lang:en] Half past three."],
    )
    asyncio.run(orch.run(turns=3))

    # Spoken sentence by sentence
    assert mouth.said == ["Okay lang!", "Ikaw?", "Half past three."]
    # Each sentence carries the brain's language tag, so the router can pick the voice
    assert mouth.langs == ["taglish", "taglish", "en"]
    # The brain was told how each line was heard
    assert brain.heard == ["(wake word) kumusta", "(follow-up) what's the time"]
    # The follow-up window uses the short timeout; after the wake word, the default
    assert ears.timeouts == [None, 5, 5]
    states = [e.state for e in events if isinstance(e, StateChanged)]
    assert states[:4] == [State.IDLE, State.LISTENING, State.THINKING, State.SPEAKING]
    assert states[-1] == State.LISTENING  # third turn: follow-up window, nobody spoke


def test_ignored_reply_is_silent_and_needs_the_wake_word_again():
    orch, ears, brain, mouth, events = make(
        lines=["and in other news", "hey"],
        replies=["[ignore]", "[mood:happy lang:en] Hi."],
    )
    asyncio.run(orch.run(turns=2))
    assert mouth.said == ["Hi."]
    assert brain.heard == ["(wake word) and in other news", "(wake word) hey"]
    assert any(isinstance(e, ReplyDone) and e.ignored for e in events)


def test_brain_failure_apologises_and_does_not_crash():
    orch, ears, brain, mouth, events = make(lines=["hello"], replies=[RuntimeError("no internet")])
    asyncio.run(orch.run(turns=1))
    assert mouth.said and "Sorry" in mouth.said[0]
    assert any(isinstance(e, Problem) and e.where == "brain" for e in events)
    assert orch.history == []  # the unanswered question isn't kept


def test_a_repeating_problem_is_reported_once_and_retries_slow_down(monkeypatch):
    import companion.orchestrator as orch
    waits = []

    async def fake_sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(orch.asyncio, "sleep", fake_sleep)

    class NoMic(orch.Orchestrator):
        async def _one_turn(self, via):
            raise RuntimeError("No input device matching 'Lite'")

    bus = EventBus()
    problems = []
    bus.subscribe(Problem, problems.append)
    o = NoMic.__new__(NoMic)
    o.bus = bus
    asyncio.run(o.run(turns=6))
    assert len(problems) == 1
    assert waits == [1.0, 2.0, 4.0, 8.0, 10.0, 10.0]


def test_hearing_nothing_after_the_wake_word_says_why():
    import companion.orchestrator as orch
    from companion.ears.base import Transcript
    from companion.events import HeardNothing

    class Silent:
        async def listen(self, frames, rate, start_timeout_s=None):
            return Transcript("", "en", 0.0, 5.0, note="mic heard nothing loud enough")

    o = orch.Orchestrator.__new__(orch.Orchestrator)
    o.bus, o.stt, o.rate, o.state = EventBus(), Silent(), 16000, None
    o.config = type("C", (), {"conversation": type("V", (), {"follow_up_seconds": 5, "beep": False})()})()

    class Mic:
        async def frames(self):
            while True:
                yield None

    o.mic = Mic()
    seen = []
    o.bus.subscribe(HeardNothing, seen.append)
    assert asyncio.run(o._one_turn("follow_up")) == "wake"
    assert seen == []                                 # silence after a follow-up is normal
