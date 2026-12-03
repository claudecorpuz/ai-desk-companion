import asyncio

from companion.config import AppConfig, DisplayConfig, FaceConfig, load_config
from companion.events import (EventBus, Problem, ReplyDone, ReplySentence, State,
                              StateChanged, WakeHeard)
from companion.face.controller import FLASH_S, HOLD_S, FaceController
from companion.face.runtime import Face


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
