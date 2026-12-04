import asyncio
import random

import pytest

from companion.config import FaceConfig
from companion.face.animator import Animator, smoothstep
from companion.face.display import MemoryDisplay
from companion.face.expression import MOODS


class FakeClock:
    """Time that only moves when the test says so."""

    def __init__(self):
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def make(**face):
    clock = FakeClock()
    config = FaceConfig(**({"glance": False, "breathe_px": 0} | face))
    animator = Animator(MemoryDisplay(), config, clock=clock, rng=random.Random(1))
    return animator, clock


def run_for(animator, clock, seconds, step=0.02):
    """Advance time in frame-sized steps, returning every face seen."""
    faces = []
    for _ in range(round(seconds / step)):
        clock.now += step
        faces.append(animator.update()[0])
    return faces


def test_smoothstep_starts_and_ends_gently():
    assert smoothstep(0) == 0 and smoothstep(1) == 1 and smoothstep(0.5) == 0.5
    assert smoothstep(0.1) < 0.1  # slower than a straight line at the start
    assert smoothstep(-1) == 0 and smoothstep(2) == 1


def test_mood_change_eases_over_mood_seconds():
    animator, clock = make(mood_seconds=0.3, blink_min_s=50, blink_max_s=60)
    animator.set_mood("happy")
    clock.now += 0.15
    halfway = animator.update()[0]
    assert 0 < halfway.blush < MOODS["happy"].blush
    clock.now += 0.2
    assert animator.update()[0].blush == MOODS["happy"].blush


def test_unknown_mood_falls_back_to_neutral():
    animator, _ = make()
    animator.set_mood("happy")
    animator.set_mood("grumpy-ish")  # not in MOODS
    assert animator.mood == "neutral"


def test_blinks_happen_within_the_configured_time():
    animator, clock = make(blink_min_s=2, blink_max_s=3, double_blink=0)
    faces = run_for(animator, clock, 3.5)
    assert min(f.eye_open for f in faces) < 0.3  # the eyes closed at some point
    assert faces[0].eye_open == 1.0              # but not straight away


def test_eyes_open_again_after_a_blink():
    animator, clock = make(blink_min_s=1, blink_max_s=1, double_blink=0)
    run_for(animator, clock, 1.5)
    assert animator.update()[0].eye_open == 1.0


def test_talking_moves_the_mouth_and_stopping_closes_it():
    animator, clock = make(blink_min_s=50, blink_max_s=60)
    animator.set_talking(True)
    talking = [f.mouth_open for f in run_for(animator, clock, 1.0)]
    assert max(talking) > 0.3 and len({round(m, 2) for m in talking}) > 5  # it moves
    animator.set_talking(False)
    run_for(animator, clock, 0.5)
    assert animator.update()[0].mouth_open == MOODS["neutral"].mouth_open


def test_look_overrides_gaze_and_settles_there():
    animator, clock = make(blink_min_s=50, blink_max_s=60)
    animator.look(0.5, -0.2)
    face = run_for(animator, clock, 1.0)[-1]
    assert face.look_x == pytest.approx(0.5) and face.look_y == pytest.approx(-0.2)


def test_glancing_moves_the_eyes_when_idle():
    animator, clock = make(glance=True, glance_min_s=0.5, glance_max_s=0.5,
                           blink_min_s=50, blink_max_s=60)
    faces = run_for(animator, clock, 3.0)
    assert len({(round(f.look_x, 2), round(f.look_y, 2)) for f in faces}) > 1


def test_a_still_face_is_not_redrawn():
    animator, clock = make(blink_min_s=50, blink_max_s=60)
    run_for(animator, clock, 1.0)  # let everything settle
    first = animator.update()
    clock.now += 0.05
    assert animator.update() == first  # identical frame, so run() will skip it


def test_run_draws_frames_and_stops():
    async def scenario():
        display = MemoryDisplay()
        animator = Animator(display, FaceConfig(fps=60))
        task = asyncio.create_task(animator.run())
        animator.set_mood("love")
        await asyncio.sleep(0.2)
        animator.stop()
        await asyncio.wait_for(task, timeout=2)
        return display

    display = asyncio.run(scenario())
    assert len(display.frames) >= 2
    assert display.frames[-1].size == (240, 240)


def test_face_config_rejects_backwards_ranges():
    with pytest.raises(ValueError):
        FaceConfig(blink_min_s=5, blink_max_s=2)


def test_glances_are_announced_so_the_head_can_follow():
    animator, clock = make(glance=True, glance_min_s=1, glance_max_s=1)
    seen = []
    animator.on_glance = lambda x, y: seen.append((x, y))
    run_for(animator, clock, 3.5)
    assert len(seen) == 3 and all(-1 <= x <= 1 and -1 <= y <= 1 for x, y in seen)
