import random

import pytest

from companion.config import HeadConfig
from companion.events import (EventBus, Glanced, LookAt, Problem, State, StateChanged, Touched,
                              WakeHeard)
from companion.head.controller import NOD_GAP_S, POSES, SLEEPY, HeadController


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeHead:
    """Records where the controller asks the head to look."""

    def __init__(self):
        self.looks: list[tuple[float, float, float | None]] = []
        self.position = (0.0, 0.0)

    def look(self, pan=None, tilt=None, speed_dps=None):
        self.looks.append((pan, tilt, speed_dps))
        self.position = (pan, tilt)

    @property
    def last(self):
        return self.looks[-1][:2]


def make(**config):
    bus, clock, head = EventBus(), FakeClock(), FakeHead()
    controller = HeadController(bus, head, HeadConfig(driver="memory", **config), clock=clock,
                                rng=random.Random(1))
    return bus, clock, head, controller


def wait(clock, controller, seconds, step=0.05):
    for _ in range(round(seconds / step)):
        clock.now += step
        controller.tick()


def test_each_state_has_its_pose():
    bus, clock, head, _ = make()
    for state in (State.LISTENING, State.THINKING, State.SPEAKING, State.IDLE):
        bus.publish(StateChanged(state))
        assert head.last == POSES[state]


def test_wake_word_perks_up_then_settles():
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.IDLE))
    bus.publish(WakeHeard(0.9))
    assert head.last[1] > 0          # chin up straight away
    wait(clock, controller, 0.5)
    assert head.last == POSES[State.IDLE]


def test_speaking_nods_now_and_then():
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.SPEAKING))
    wait(clock, controller, NOD_GAP_S[1] * 2)
    tilts = [t for _, t, _ in head.looks]
    assert min(tilts) < POSES[State.SPEAKING][1]   # dipped for a nod
    assert head.last == POSES[State.SPEAKING]      # and came back


def test_no_nods_once_speaking_is_over():
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.SPEAKING))
    bus.publish(StateChanged(State.IDLE))
    count = len(head.looks)
    wait(clock, controller, 5)
    assert len(head.looks) == count


@pytest.mark.parametrize("gesture", ["tap", "double_tap", "long_press"])
def test_touches_make_a_gesture_and_return(gesture):
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.IDLE))
    count = len(head.looks)
    bus.publish(Touched(gesture, 120, 120))
    wait(clock, controller, 3)
    assert len(head.looks) > count + 1
    assert head.last == POSES[State.IDLE]


def test_touches_are_ignored_during_a_conversation():
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.LISTENING))
    count = len(head.looks)
    bus.publish(Touched("tap", 120, 120))
    wait(clock, controller, 1)
    assert len(head.looks) == count


def test_swipe_left_turns_to_his_right_like_the_eyes():
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.IDLE))
    bus.publish(Touched("swipe_left", 120, 120))
    assert head.last[0] > 0


def test_glances_turn_the_head_the_way_the_eyes_look():
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.IDLE))
    bus.publish(Glanced(0.5, 0.0))   # eyes to YOUR right = his left
    assert head.last[0] < 0
    bus.publish(StateChanged(State.LISTENING))
    count = len(head.looks)
    bus.publish(Glanced(0.5, 0.0))   # not while in a conversation
    assert len(head.looks) == count


def test_glances_can_be_switched_off():
    bus, clock, head, controller = make(idle_glances=False)
    bus.publish(StateChanged(State.IDLE))
    count = len(head.looks)
    bus.publish(Glanced(0.5, 0.0))
    assert len(head.looks) == count


def test_droops_when_sleepy_and_a_touch_wakes_him():
    bus, clock, head, controller = make(sleepy_after_min=1)
    bus.publish(StateChanged(State.IDLE))
    wait(clock, controller, 61)
    assert controller.sleeping and head.last == SLEEPY
    bus.publish(Touched("tap", 120, 120))
    assert not controller.sleeping
    wait(clock, controller, 1)
    assert head.last == POSES[State.IDLE]


def test_problem_droops_briefly():
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.IDLE))
    bus.publish(Problem("brain", "no internet"))
    assert head.last[1] < 0
    wait(clock, controller, 2.5)
    assert head.last == POSES[State.IDLE]


def test_liveliness_scales_every_move():
    bus, clock, head, _ = make(liveliness=0.5)
    bus.publish(StateChanged(State.THINKING))
    assert head.last == (POSES[State.THINKING][0] / 2, POSES[State.THINKING][1] / 2)
    bus2, _, still, _ = make(liveliness=0)
    bus2.publish(StateChanged(State.THINKING))
    assert still.last == (0, 0)


def test_look_at_turns_part_way_towards_it():
    bus, clock, head, controller = make()
    bus.publish(StateChanged(State.LISTENING))
    head.position = (0.0, 0.0)
    bus.publish(LookAt(1.0, 0.0))     # right edge of the picture = his right
    pan, tilt = head.last
    assert 0 < pan < 33               # turns towards it, but only part of the way
    count = len(head.looks)
    bus.publish(LookAt(None))         # lost it: stay put
    assert len(head.looks) == count


# --- roll mode (option E): the tilt servo cocks the head sideways ---

from companion.head.controller import ROLL_POSES, ROLL_SLEEPY  # noqa: E402


def test_roll_mode_uses_head_cocks():
    bus, clock, head, controller = make(tilt_mode="roll")
    bus.publish(StateChanged(State.LISTENING))
    assert head.last == ROLL_POSES[State.LISTENING] and head.last[1] > 0   # curious cock
    bus.publish(StateChanged(State.THINKING))
    assert head.last == ROLL_POSES[State.THINKING] and head.last[1] < 0    # leans the other way


def test_roll_mode_sways_both_ways_while_speaking():
    bus, clock, head, controller = make(tilt_mode="roll")
    bus.publish(StateChanged(State.SPEAKING))
    wait(clock, controller, 6)
    leans = [tilt for _, tilt, _ in head.looks]
    assert max(leans) > 0 and min(leans) < 0                   # a sway, not a one-way nod
    assert head.looks[-1][:2] == ROLL_POSES[State.SPEAKING] or 0 in leans[1:]  # comes back upright between sways


def test_roll_mode_gets_sleepy_by_leaning():
    bus, clock, head, controller = make(tilt_mode="roll", sleepy_after_min=1)
    bus.publish(StateChanged(State.IDLE))
    wait(clock, controller, 61)
    assert controller.sleeping and head.last == ROLL_SLEEPY


def test_roll_mode_glances_and_look_at_only_turn():
    bus, clock, head, controller = make(tilt_mode="roll")
    bus.publish(StateChanged(State.IDLE))
    bus.publish(Glanced(1.0, 1.0))
    assert head.last[1] == 0
    bus.publish(StateChanged(State.LISTENING))
    head.position = (0.0, ROLL_POSES[State.LISTENING][1])
    bus.publish(LookAt(0.5, 1.0))                              # something up and to the right
    pan, tilt = head.last
    assert pan > 0 and tilt == ROLL_POSES[State.LISTENING][1]  # turned, didn't lean for it


# --- HeadRuntime: start and stop the whole head ---

import asyncio  # noqa: E402

from companion.config import load_config  # noqa: E402
from companion.head.runtime import HeadRuntime  # noqa: E402


def config_with_head(**head):
    base = load_config()
    return base.model_copy(update={"head": HeadConfig(**head)})


def test_head_runtime_returns_none_when_turned_off():
    assert HeadRuntime.start(config_with_head(driver="none"), EventBus()) is None


def test_a_broken_servo_board_keeps_july_going(monkeypatch):
    def broken(config):
        raise OSError("no I2C device at 0x44")

    monkeypatch.setattr("companion.head.runtime.make_servos", broken)
    said = []
    assert HeadRuntime.start(config_with_head(driver="memory"), EventBus(), report=said.append) is None
    assert "carrying on without a head" in said[0]


def test_head_runtime_reacts_then_parks_and_relaxes():
    async def scenario():
        bus = EventBus()
        runtime = HeadRuntime.start(config_with_head(driver="memory"), bus)
        bus.publish(StateChanged(State.THINKING))
        await asyncio.sleep(0.5)
        moved = dict(runtime.servos.pulses)
        await runtime.close()
        return runtime, moved

    runtime, moved = asyncio.run(scenario())
    assert moved[1] != 1500                               # turned for the thinking pose
    assert runtime.servos.closed
    assert [p for ch, p in runtime.servos.history if ch == 1 and p][-1] == 1500  # parked in the middle
