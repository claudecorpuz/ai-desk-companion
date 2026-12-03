import asyncio

import pytest

from companion.config import AppConfig, DisplayConfig, FaceConfig, TouchConfig, load_config
from companion.events import (EventBus, Problem, ReplyDone, ReplySentence, State,
                              StateChanged, Touched, WakeHeard)
from companion.face.controller import FLASH_S, HOLD_S, SWIPE_LOOK_S, FaceController
from companion.face.runtime import Face
from companion.face.touch import Gesture


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeAnimator:
    """Records what the controller asks for."""

    def __init__(self):
        self.mood, self.talking, self.gaze = "neutral", False, None

    def set_mood(self, mood):
        self.mood = mood

    def set_talking(self, talking):
        self.talking = talking

    def look(self, x, y=0.0):
        self.gaze = None if x is None else (x, y)


def make(sleepy_after_min=5):
    bus, clock, animator = EventBus(), FakeClock(), FakeAnimator()
    controller = FaceController(bus, animator, FaceConfig(sleepy_after_min=sleepy_after_min),
                                clock=clock)
    return bus, clock, animator, controller


def wait(clock, controller, seconds):
    clock.now += seconds
    controller.tick()


def test_a_whole_conversation():
    bus, clock, face, controller = make()
    bus.publish(StateChanged(State.IDLE))
    assert face.mood == "neutral" and face.gaze is None  # free to look around

    bus.publish(WakeHeard(0.9))
    assert face.mood == "surprised"
    bus.publish(StateChanged(State.LISTENING))
    assert face.mood == "surprised"           # the flash isn't cut short...
    wait(clock, controller, FLASH_S + 0.01)
    assert face.mood == "listening"           # ...then attentive
    assert face.gaze == (0.0, 0.0)            # looking at you

    bus.publish(StateChanged(State.THINKING))
    assert face.mood == "thinking" and not face.talking
    bus.publish(ReplySentence("Ha, nice one.", "happy", "en"))
    assert face.mood == "thinking"            # not speaking yet

    bus.publish(StateChanged(State.SPEAKING))
    assert face.mood == "happy" and face.talking

    bus.publish(ReplyDone("happy", ignored=False))
    assert not face.talking
    bus.publish(StateChanged(State.LISTENING))  # the follow-up window
    assert face.mood == "happy"                 # the mood lingers...
    wait(clock, controller, HOLD_S + 0.01)
    assert face.mood == "listening"             # ...then back to attentive


def test_ignored_reply_does_not_linger():
    bus, clock, face, controller = make()
    bus.publish(StateChanged(State.THINKING))
    bus.publish(ReplyDone("neutral", ignored=True))
    bus.publish(StateChanged(State.IDLE))
    assert face.mood == "neutral"


def test_problem_looks_sad_then_recovers():
    bus, clock, face, controller = make()
    bus.publish(Problem("brain", "timeout"))
    bus.publish(StateChanged(State.IDLE))
    assert face.mood == "sad" and not face.talking
    wait(clock, controller, HOLD_S + 0.01)
    assert face.mood == "neutral"


def test_sleepy_after_quiet_minutes_and_wakes_up():
    bus, clock, face, controller = make(sleepy_after_min=1)
    bus.publish(StateChanged(State.IDLE))
    wait(clock, controller, 59)
    assert face.mood == "neutral"
    wait(clock, controller, 2)
    assert face.mood == "sleepy"
    bus.publish(WakeHeard(0.8))
    assert face.mood == "surprised"  # startled awake


def test_sleepy_can_be_turned_off():
    bus, clock, face, controller = make(sleepy_after_min=0)
    bus.publish(StateChanged(State.IDLE))
    wait(clock, controller, 3600)
    assert face.mood == "neutral"


def test_face_start_returns_none_when_turned_off():
    config = load_config().model_copy(update={"display": DisplayConfig(driver="none")})
    assert Face.start(config, EventBus()) is None


def test_face_starts_draws_and_closes_with_memory_display():
    async def scenario():
        base = load_config()
        config: AppConfig = base.model_copy(update={
            "display": DisplayConfig(driver="memory"), "face": FaceConfig(fps=60)})
        bus = EventBus()
        face = Face.start(config, bus)
        bus.publish(StateChanged(State.THINKING))
        await asyncio.sleep(0.2)
        await face.close()
        return face

    face = asyncio.run(scenario())
    assert face.display.frames and face.display.closed
    assert face.animator.mood == "thinking"


# --- touches ----------------------------------------------------------------------------

def touch(bus, gesture):
    bus.publish(Touched(gesture, 120, 120))


@pytest.mark.parametrize("gesture, mood, seconds", [
    ("tap", "happy", 1.5), ("double_tap", "surprised", 1.0), ("long_press", "love", 2.5)])
def test_touch_shows_its_reaction_then_neutral(gesture, mood, seconds):
    bus, clock, face, controller = make()
    bus.publish(StateChanged(State.IDLE))
    touch(bus, gesture)
    assert face.mood == mood
    wait(clock, controller, seconds - 0.1)
    assert face.mood == mood
    wait(clock, controller, 0.2)
    assert face.mood == "neutral"


def test_touch_reactions_come_from_config():
    bus, clock, animator = EventBus(), FakeClock(), FakeAnimator()
    config = FaceConfig(touch_reactions={"tap": {"mood": "excited", "seconds": 3}})
    FaceController(bus, animator, config, clock=clock)
    bus.publish(StateChanged(State.IDLE))
    touch(bus, "tap")
    assert animator.mood == "excited"
    touch(bus, "long_press")  # not in this config: nothing happens
    assert animator.mood == "excited"


@pytest.mark.parametrize("state", [State.LISTENING, State.THINKING, State.SPEAKING])
def test_touch_is_ignored_during_a_conversation(state):
    bus, clock, face, controller = make()
    bus.publish(StateChanged(state))
    before = (face.mood, face.gaze)
    touch(bus, "tap")
    touch(bus, "swipe_left")
    assert (face.mood, face.gaze) == before


def test_swipe_moves_the_eyes_for_a_moment():
    bus, clock, face, controller = make()
    bus.publish(StateChanged(State.IDLE))
    touch(bus, "swipe_left")
    assert face.gaze == (-0.8, 0.0)
    wait(clock, controller, SWIPE_LOOK_S + 0.1)
    assert face.gaze is None  # free to glance around again


def test_conversation_takes_over_a_swipe_look():
    bus, clock, face, controller = make()
    bus.publish(StateChanged(State.IDLE))
    touch(bus, "swipe_up")
    bus.publish(StateChanged(State.LISTENING))
    wait(clock, controller, SWIPE_LOOK_S + 0.1)
    assert face.gaze == (0.0, 0.0)  # still looking at you, not set free by the old swipe


def test_touch_wakes_a_sleepy_july_and_restarts_the_timer():
    bus, clock, face, controller = make(sleepy_after_min=5)
    bus.publish(StateChanged(State.IDLE))
    wait(clock, controller, 5 * 60 + 1)
    assert face.mood == "sleepy"
    touch(bus, "swipe_right")
    assert face.mood == "neutral"
    wait(clock, controller, 4 * 60)  # less than 5 minutes after the touch
    assert face.mood == "neutral"
    wait(clock, controller, 61)
    assert face.mood == "sleepy"


def test_face_start_publishes_touches_from_the_memory_touch():
    async def scenario():
        base = load_config()
        config = base.model_copy(update={
            "display": DisplayConfig(driver="memory"),
            "touch": TouchConfig(driver="memory")})
        bus = EventBus()
        seen = []
        bus.subscribe(Touched, seen.append)
        face = Face.start(config, bus)
        bus.publish(StateChanged(State.IDLE))
        face.touch.press(Gesture.LONG_PRESS, 10, 20)
        await asyncio.sleep(0.05)  # call_on_loop hands it over on the next loop turn
        mood = face.animator.mood
        await face.close()
        return seen, mood, face

    seen, mood, face = asyncio.run(scenario())
    assert seen == [Touched("long_press", 10, 20)]
    assert mood == "love"
    assert face.touch.closed


def test_a_broken_touch_chip_keeps_the_face(monkeypatch):
    import companion.face.runtime as runtime

    def broken(*args):
        raise RuntimeError("chip doesn't answer")

    monkeypatch.setattr(runtime, "make_touch", broken)

    async def scenario():
        config = load_config().model_copy(update={"display": DisplayConfig(driver="memory")})
        messages = []
        face = Face.start(config, EventBus(), report=messages.append)
        await face.close()
        return face, messages

    face, messages = asyncio.run(scenario())
    assert face is not None and face.touch is None
    assert "touch didn't start" in messages[0]
