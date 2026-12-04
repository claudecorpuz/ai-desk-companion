"""Connects the head to the conversation, like FaceController does for the face: listens on
the event bus and tells the Head where to point. The orchestrator never knows the head exists.

  idle       facing ahead; turns along with the eyes' glances; droops after
             head.sleepy_after_min quiet minutes
  wake word  a quick perk up
  listening  looking at you, chin slightly up (attentive)
  thinking   looks up and aside, as people do when they think
  speaking   small nods every second or two
  a problem  a short droop
  touched    (idle only) tap = little wiggle, double tap = bounce, long press = lean in,
             swipe = turn the way it went; any touch wakes him from sleepy
  LookAt     (camera, Phase 5) turns towards what it sees

All angles are degrees from centre (pan + = July's right, tilt + = up) and are multiplied by
head.liveliness, so 0.5 = a calmer July, 0 = a head that stays put.
"""
import asyncio
import random
import time
from collections.abc import Callable

from companion.config import HeadConfig
from companion.events import (EventBus, Glanced, LookAt, Problem, State, StateChanged, Touched,
                              WakeHeard)
from companion.head.head import Head

TICK_S = 0.05

# Resting poses per state: (pan, tilt)
POSES = {
    State.IDLE: (0.0, 0.0),
    State.LISTENING: (0.0, 6.0),
    State.THINKING: (12.0, 9.0),
    State.SPEAKING: (0.0, 3.0),
}
SLEEPY = (0.0, -15.0)
GLANCE = (15.0, 6.0)        # how far the head follows the eyes' glances (pan, tilt at x, y = 1)
FOLLOW_GAIN = 0.5           # LookAt: move half way each time, so the head never overshoots
CAMERA_HALF_FOV = (33.0, 20.0)  # Camera Module 3: 66 x 41 degrees

# Gestures: (seconds from start, pan offset, tilt offset, speed in deg/s), offsets from the pose.
# Each ends back at (0, 0) = the pose.
WIGGLE = [(0.0, -6, 0, 250), (0.15, 6, 0, 250), (0.30, -4, 0, 250), (0.45, 0, 0, 200)]
BOUNCE = [(0.0, 0, 10, 250), (0.2, 0, -3, 200), (0.4, 0, 0, 150)]
LEAN_IN = [(0.0, 0, -8, 40), (2.5, 0, 0, 40)]
PERK_UP = [(0.0, 0, 8, 220), (0.3, 0, 0, 120)]
DROOP = [(0.0, 0, -10, 60), (2.0, 0, 0, 60)]
NOD = [(0.0, 0, -4, 120), (0.2, 0, 2, 120), (0.4, 0, 0, 100)]
NOD_GAP_S = (1.2, 2.8)
SWIPES = {"swipe_left": (1.0, 0.0), "swipe_right": (-1.0, 0.0),   # same way the eyes follow it
          "swipe_up": (0.0, 1.0), "swipe_down": (0.0, -1.0)}
SWIPE_TURN = (20.0, 10.0)
SWIPE_HOLD_S = 1.0
TOUCH_GESTURES = {"tap": WIGGLE, "double_tap": BOUNCE, "long_press": LEAN_IN}

Step = tuple[float, float, float, float]


class HeadController:
    def __init__(self, bus: EventBus, head: Head, config: HeadConfig,
                 clock: Callable[[], float] = time.monotonic, rng: random.Random | None = None):
        self.head, self.config, self.clock = head, config, clock
        self.rng = rng or random.Random()
        self.state: State | None = None
        self._pose = (0.0, 0.0)
        self._steps: list[tuple[float, float, float, float]] = []  # (when, pan, tilt, speed)
        self._next_nod: float | None = None
        self._sleepy_at: float | None = None
        self.sleeping = False
        self._running = False

        bus.subscribe(StateChanged, self._on_state)
        bus.subscribe(WakeHeard, self._on_wake)
        bus.subscribe(Problem, self._on_problem)
        bus.subscribe(Touched, self._on_touched)
        bus.subscribe(Glanced, self._on_glanced)
        bus.subscribe(LookAt, self._on_look_at)

    # --- moving -------------------------------------------------------------------------
    def _scaled(self, pan: float, tilt: float) -> tuple[float, float]:
        return pan * self.config.liveliness, tilt * self.config.liveliness

    def _set_pose(self, pan: float, tilt: float, speed: float | None = None) -> None:
        """Where to rest; cancels any gesture in progress."""
        self._pose = self._scaled(pan, tilt)
        self._steps.clear()
        self.head.look(*self._pose, speed_dps=speed)

    def _gesture(self, steps: list[Step]) -> None:
        """A short move made of timed steps, relative to the pose, ending back at it."""
        now = self.clock()
        self._steps = [(now + at, *self._scaled(pan, tilt), speed) for at, pan, tilt, speed in steps]
        self.tick(now)  # the first step starts straight away

    def _wake_up(self, now: float) -> None:
        minutes = self.config.sleepy_after_min
        self._sleepy_at = now + minutes * 60 if minutes > 0 else None
        if self.sleeping:
            self.sleeping = False
            self._set_pose(*POSES[State.IDLE], speed=45)

    # --- event handlers (called by the bus; must return quickly) -----------------------
    def _on_state(self, event: StateChanged) -> None:
        self.state = event.state
        now = self.clock()
        self.sleeping = False
        self._next_nod = None
        if event.state == State.IDLE:
            self._wake_up(now)
        else:
            self._sleepy_at = None
        if event.state == State.SPEAKING:
            self._next_nod = now + self.rng.uniform(*NOD_GAP_S) / 2
        self._set_pose(*POSES[event.state], speed=60 if event.state == State.IDLE else None)

    def _on_wake(self, event: WakeHeard) -> None:
        self.sleeping = False
        self._gesture(PERK_UP)

    def _on_problem(self, event: Problem) -> None:
        self._gesture(DROOP)

    def _idle(self) -> bool:
        return self.state in (None, State.IDLE)

    def _on_touched(self, event: Touched) -> None:
        if not self._idle():
            return  # during a conversation the head is busy with the conversation
        self._wake_up(self.clock())
        if event.gesture in SWIPES:
            x, y = SWIPES[event.gesture]
            pan, tilt = x * SWIPE_TURN[0], y * SWIPE_TURN[1]
            self._gesture([(0.0, pan, tilt, 120), (SWIPE_HOLD_S, 0, 0, 60)])
        elif event.gesture in TOUCH_GESTURES:
            self._gesture(TOUCH_GESTURES[event.gesture])

    def _on_glanced(self, event: Glanced) -> None:
        if not (self.config.idle_glances and self._idle()) or self.sleeping or self._steps:
            return
        # The eyes look to YOUR right (x +) = July looks to HIS left = pan -
        pan, tilt = self._scaled(-event.x * GLANCE[0], -event.y * GLANCE[1])
        self.head.look(self._pose[0] + pan, self._pose[1] + tilt, speed_dps=60)

    def _on_look_at(self, event: LookAt) -> None:
        if event.x is None or self.sleeping:
            return
        pan, tilt = self.head.position
        pan += event.x * CAMERA_HALF_FOV[0] * FOLLOW_GAIN
        tilt += event.y * CAMERA_HALF_FOV[1] * FOLLOW_GAIN
        self._steps.clear()
        self._pose = (pan, tilt)  # not scaled: this is where something really is
        self.head.look(pan, tilt)

    # --- timed changes ------------------------------------------------------------------
    def tick(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        while self._steps and now >= self._steps[0][0]:
            _, pan, tilt, speed = self._steps.pop(0)
            self.head.look(self._pose[0] + pan, self._pose[1] + tilt, speed_dps=speed)
        if self._next_nod is not None and now >= self._next_nod and not self._steps:
            self._gesture(NOD)
            self._next_nod = now + self.rng.uniform(*NOD_GAP_S)
        if self._sleepy_at is not None and now >= self._sleepy_at and not self._steps:
            self._sleepy_at = None
            self.sleeping = True
            self._set_pose(*SLEEPY, speed=15)  # slowly, like nodding off

    async def run(self) -> None:
        self._running = True
        while self._running:
            self.tick()
            await asyncio.sleep(TICK_S)

    def stop(self) -> None:
        self._running = False
