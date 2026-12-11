import asyncio

import numpy as np
import pytest

from companion.config import HeadConfig, VisionConfig, load_config
from companion.events import (EventBus, FaceLost, FaceSeen, Glanced, Greet, LookAt, State,
                              StateChanged)
from companion.vision.camera import MemoryCamera
from companion.vision.controller import Sighting, VisionController
from companion.vision.detector import FoundFace


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def face_at(cx: float, cy: float, size: float = 100) -> FoundFace:
    return FoundFace(cx - size / 2, cy - size / 2, size, size, 0.95, ((0, 0),) * 5,
                     np.zeros(15, dtype=np.float32))


def make(**vision):
    bus, clock = EventBus(), Clock()
    events = []
    for kind in (FaceSeen, FaceLost, Greet, LookAt):
        bus.subscribe(kind, events.append)
    config = VisionConfig(**vision)
    camera = MemoryCamera([np.zeros((480, 640, 3), dtype=np.uint8)])
    controller = VisionController(bus, camera, detector=None, config=config, clock=clock,
                                  report=lambda _: None)
    return controller, bus, clock, events


def seen(clock, *faces, name=None, checked=False):
    return Sighting(list(faces), 640, 480, checked=checked, name=name, timestamp=clock.now)


def kinds(events):
    return [type(e).__name__ for e in events]


# --- appearing, recognising, leaving ---

def test_a_stranger_appears_then_is_recognised_then_leaves():
    vision, bus, clock, events = make()
    vision.update(seen(clock, face_at(320, 240)))                  # centred: no LookAt
    assert kinds(events) == ["FaceSeen"] and events[0].name is None and events[0].new
    clock.now = 1.0
    vision.update(seen(clock, face_at(320, 240), name="claude", checked=True))
    assert kinds(events)[1:] == ["FaceSeen", "Greet"]
    assert events[1].name == "claude" and events[2].name == "claude"
    clock.now = 2.0
    vision.update(seen(clock))                                      # a gap shorter than lost_after_s
    assert len(events) == 3
    clock.now = 3.5
    vision.update(seen(clock))
    assert kinds(events)[-1] == "FaceLost" and vision.name is None


def test_a_name_survives_a_bad_angle_but_not_a_different_person():
    vision, bus, clock, events = make(greet=False)
    vision.update(seen(clock, face_at(320, 240), name="claude", checked=True))
    clock.now = 1
    vision.update(seen(clock, face_at(320, 240), name=None, checked=True))  # side-on: stranger
    assert vision.name == "claude"
    clock.now = 2
    vision.update(seen(clock, face_at(320, 240), name="maria", checked=True))
    assert vision.name == "maria" and events[-1].name == "maria"


def test_still_here_keeps_telling_every_so_often():
    vision, bus, clock, events = make(still_here_s=30)
    vision.update(seen(clock, face_at(320, 240)))
    for t in range(1, 30):
        clock.now = t
        vision.update(seen(clock, face_at(320, 240)))
    assert len(events) == 1
    clock.now = 30
    vision.update(seen(clock, face_at(320, 240)))
    assert len(events) == 2 and events[-1].new is False


# --- following ---

def test_follows_an_off_centre_face_but_not_while_thinking():
    vision, bus, clock, events = make(fov_deg=(70, 43))
    vision.update(seen(clock, face_at(480, 240)))                  # to July's right
    look = [e for e in events if isinstance(e, LookAt)][-1]
    assert look.x == pytest.approx(0.5) and look.fov_deg == (70, 43)
    bus.publish(StateChanged(State.THINKING))
    events.clear()
    vision.update(seen(clock, face_at(480, 240)))
    assert not any(isinstance(e, LookAt) for e in events)


def test_follow_can_be_switched_off():
    vision, bus, clock, events = make(follow=False)
    vision.update(seen(clock, face_at(600, 240)))
    assert not any(isinstance(e, LookAt) for e in events)


def test_follows_the_biggest_face():
    vision, bus, clock, events = make()
    # the detector sorts biggest first; the controller follows faces[0]
    vision.update(seen(clock, face_at(100, 240, size=150), face_at(600, 240, size=50)))
    look = [e for e in events if isinstance(e, LookAt)][-1]
    assert look.x < 0


# --- greeting ---

def test_greets_at_most_once_per_greet_every_min():
    vision, bus, clock, events = make(greet_every_min=120)
    vision.update(seen(clock, face_at(320, 240), name="claude", checked=True))
    clock.now = 10
    vision.update(seen(clock))                                      # leaves
    clock.now = 60
    vision.update(seen(clock, face_at(320, 240), name="claude", checked=True))  # back in a minute
    assert kinds(events).count("Greet") == 1
    clock.now = 10 + 121 * 60
    vision.update(seen(clock))
    clock.now += 60
    vision.update(seen(clock, face_at(320, 240), name="claude", checked=True))
    assert kinds(events).count("Greet") == 2


def test_strangers_are_not_greeted_and_greet_can_be_off():
    vision, bus, clock, events = make()
    vision.update(seen(clock, face_at(320, 240), name=None, checked=True))
    assert "Greet" not in kinds(events)
    vision2, _, clock2, events2 = make(greet=False)
    vision2.update(seen(clock2, face_at(320, 240), name="claude", checked=True))
    assert "Greet" not in kinds(events2)


def test_recognised_mid_conversation_waits_for_idle():
    vision, bus, clock, events = make()
    bus.publish(StateChanged(State.SPEAKING))
    vision.update(seen(clock, face_at(320, 240), name="claude", checked=True))
    assert "Greet" not in kinds(events)
    bus.publish(StateChanged(State.IDLE))
    assert kinds(events).count("Greet") == 1


def test_recognises_only_every_so_often():
    vision, bus, clock, events = make(recognise_every_s=1.0)
    assert vision.due_to_recognise(clock.now)
    vision.update(seen(clock, face_at(320, 240), checked=True))
    clock.now = 0.5
    assert not vision.due_to_recognise(clock.now)
    clock.now = 1.0
    assert vision.due_to_recognise(clock.now)


def test_look_once_turns_the_picture_back_and_recognises(monkeypatch):
    import companion.vision.controller as module

    turned = []
    monkeypatch.setattr(module, "unlean", lambda frame, deg: turned.append(deg) or frame)

    class Detector:
        def find(self, frame):
            return [face_at(320, 240)]

    class Recognizer:
        def embed(self, frame, face):
            return np.array([1.0, 0.0])

    bus = EventBus()
    camera = MemoryCamera([np.zeros((480, 640, 3), dtype=np.uint8)])
    vision = VisionController(bus, camera, Detector(), VisionConfig(), Recognizer(),
                              {"claude": np.array([0.9, 0.1])}, lean=lambda: 8.0)
    sighting = vision.look_once(recognise=True)
    assert turned == [8.0] and sighting.name == "claude" and sighting.checked
    assert vision.look_once(recognise=False).checked is False


# --- the orchestrator says hello ---

from tests.test_orchestrator import FakeBrain, FakeEars, FakeMic, FakeMouth, FakeSpeaker  # noqa: E402
from companion.orchestrator import Orchestrator  # noqa: E402


class NeverWake:
    """Nobody says the wake word."""

    async def wait(self, frames):
        while True:
            await anext(frames)


def test_greet_wins_the_race_against_the_wake_word():
    bus = EventBus()
    brain, mouth = FakeBrain(["[happy|en] Hey Claude, welcome back."]), FakeMouth()
    orch = Orchestrator(load_config(), bus, FakeMic(), FakeSpeaker(), NeverWake(),
                        FakeEars([]), brain, mouth)
    # Ask for the hello the moment July goes idle: the request must not get lost
    bus.subscribe(StateChanged, lambda e: bus.publish(Greet("claude")) if e.state == State.IDLE else None)
    asyncio.run(asyncio.wait_for(orch.run(turns=1), timeout=2))
    assert brain.heard == ["(camera) Claude just came into view."]
    assert mouth.said and "Claude" in mouth.said[0]


def test_greet_is_ignored_when_not_idle():
    bus = EventBus()
    orch = Orchestrator(load_config(), bus, FakeMic(), FakeSpeaker(), NeverWake(),
                        FakeEars([]), FakeBrain([]), FakeMouth())
    orch.state = State.SPEAKING
    bus.publish(Greet("claude"))
    assert orch._greet is None and not orch._greet_ready.is_set()


# --- head and face react ---

from companion.head.controller import FOLLOW_HOLD_S, HeadController  # noqa: E402
from companion.head.head import Head  # noqa: E402
from companion.head.servos import MemoryServos  # noqa: E402


def make_head(**config):
    bus, clock = EventBus(), Clock()
    head = Head(MemoryServos(), HeadConfig(**config), report=lambda _: None)
    asked = []
    head.look = lambda pan=None, tilt=None, speed_dps=None: asked.append((pan, tilt))
    controller = HeadController(bus, head, HeadConfig(**config), clock=clock)
    return controller, bus, clock, asked


def test_head_ignores_glances_while_following_someone():
    controller, bus, clock, asked = make_head(tilt_mode="roll")
    bus.publish(StateChanged(State.IDLE))
    bus.publish(LookAt(0.5, 0.0, (66, 41)))
    asked.clear()
    clock.now = FOLLOW_HOLD_S - 0.5
    bus.publish(Glanced(0.8, 0.0))
    assert asked == []
    clock.now = FOLLOW_HOLD_S + 0.5
    bus.publish(Glanced(0.8, 0.0))
    assert asked


def test_head_poses_stay_around_the_face_being_followed():
    controller, bus, clock, asked = make_head(tilt_mode="roll")
    bus.publish(StateChanged(State.IDLE))
    bus.publish(LookAt(1.0, 0.0, (40, 30)))   # face 10 degrees to July's right (20 * 0.5)
    bus.publish(StateChanged(State.LISTENING))
    pan, _ = asked[-1]
    listening_pan = controller.moves.poses[State.LISTENING][0]
    assert pan == pytest.approx(10 + listening_pan)
    bus.publish(FaceLost())
    bus.publish(StateChanged(State.IDLE))
    assert asked[-1][0] == pytest.approx(controller.moves.poses[State.IDLE][0])


def test_a_face_wakes_a_sleepy_head():
    controller, bus, clock, asked = make_head(sleepy_after_min=1)
    bus.publish(StateChanged(State.IDLE))
    clock.now = 61
    controller.tick()
    assert controller.sleeping
    bus.publish(FaceSeen(None, 0, 0))
    assert not controller.sleeping


def test_face_looks_happy_when_it_recognises_someone():
    from companion.config import FaceConfig
    from companion.face.controller import FaceController

    class Animator:
        def __init__(self):
            self.moods = []

        def set_mood(self, mood):
            self.moods.append(mood)

        def set_talking(self, on):
            pass

        def look(self, *args):
            pass

    bus, animator = EventBus(), Animator()
    FaceController(bus, animator, FaceConfig(), clock=Clock())
    bus.publish(StateChanged(State.IDLE))
    bus.publish(FaceSeen(None, 0, 0))        # a stranger: no fuss
    assert "happy" not in animator.moods
    bus.publish(FaceSeen("claude", 0, 0))
    assert animator.moods[-1] == "happy"
