"""Brings the face to life: eases between moods, blinks, glances, breathes, talks.

Other code only *tells* the animator what it wants (set_mood, set_talking, look);
those calls return at once. One asyncio task draws frames on its own schedule,
like a game loop. update(now) works out the face for a moment in time, so tests
can drive it with a fake clock.
"""
import asyncio
import math
import random
import time
from collections.abc import Callable
from dataclasses import replace

from companion.config import FaceConfig
from companion.face.display import Display
from companion.face.expression import MOODS, Expression, blend
from companion.face.render import FaceRenderer

BLINK_S = 0.16          # one blink: close and open again
DOUBLE_BLINK_GAP_S = 0.12
GAZE_SPEED = 12.0       # how quickly the eyes reach where they're looking (per second)
TALK_FADE_S = 0.12      # mouth eases into and out of talking
BREATH_S = 4.0          # one slow breath


def smoothstep(t: float) -> float:
    """Ease in and out: starts slow, speeds up, slows down again (0..1 -> 0..1)."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class Animator:
    def __init__(self, display: Display, config: FaceConfig, renderer: FaceRenderer | None = None,
                 clock: Callable[[], float] = time.monotonic, rng: random.Random | None = None,
                 report: Callable[[str], None] = print):
        self.display, self.config = display, config
        self.report = report
        self.renderer = renderer or FaceRenderer(display.width, display.height)
        self.clock = clock
        self.rng = rng or random.Random()
        now = clock()

        self.mood = "neutral"
        self._from = self._to = MOODS["neutral"]
        self._mood_start = now

        self._blinks: list[float] = []  # start times of blinks to come
        self._schedule_blink(now)

        self._gaze = [0.0, 0.0]          # where the eyes point now (added to the mood's own look)
        self._gaze_target = (0.0, 0.0)
        self._look_override: tuple[float, float] | None = None
        self._next_glance = now + self._between(config.glance_min_s, config.glance_max_s)

        self._talking = False
        self._talk_level = 0.0           # 0 = mouth at rest, 1 = fully talking
        self._last_update = now
        self._start = now

        # Called with (x, y) each time the eyes pick a glance, so the head can turn with them
        self.on_glance: Callable[[float, float], None] | None = None

        self._running = False
        self._last_drawn: tuple[Expression, int] | None = None
        self.frames_drawn = 0
        self.draw_seconds = 0.0  # total time spent drawing + sending, for stats

    # --- what the rest of July can ask for (all return at once) -------------------
    def set_mood(self, mood: str) -> None:
        if mood not in MOODS:
            mood = "neutral"  # the brain might invent a mood; never crash over it
        if mood == self.mood:
            return
        now = self.clock()
        self._from = self._base(now)  # start from wherever the face is right now
        self._to = MOODS[mood]
        self._mood_start = now
        self.mood = mood

    def set_talking(self, talking: bool) -> None:
        self._talking = talking

    def look(self, x: float | None, y: float = 0.0) -> None:
        """Look at a point (-1..1 each way), e.g. your face from the camera. None = free again."""
        self._look_override = None if x is None else (x, y)

    # --- working out the face for a moment in time --------------------------------
    def _between(self, low: float, high: float) -> float:
        return self.rng.uniform(low, high)

    def _schedule_blink(self, after: float) -> None:
        first = after + self._between(self.config.blink_min_s, self.config.blink_max_s)
        self._blinks = [first]
        if self.rng.random() < self.config.double_blink:
            self._blinks.append(first + BLINK_S + DOUBLE_BLINK_GAP_S)

    def _base(self, now: float) -> Expression:
        if self.config.mood_seconds <= 0:
            return self._to
        progress = (now - self._mood_start) / self.config.mood_seconds
        if progress >= 1:
            return self._to
        return blend(self._from, self._to, smoothstep(progress))

    def _blink_amount(self, now: float) -> float:
        """0 = eyes as normal, 1 = fully shut (the middle of a blink)."""
        while self._blinks and now > self._blinks[0] + BLINK_S:
            self._blinks.pop(0)
            if not self._blinks:
                self._schedule_blink(now)
        if not self._blinks or now < self._blinks[0]:
            return 0.0
        phase = (now - self._blinks[0]) / BLINK_S  # 0 -> 1 over the blink
        return 1 - abs(phase * 2 - 1)              # 0 -> 1 -> 0, a triangle

    def _update_gaze(self, now: float, dt: float) -> None:
        if self._look_override is not None:
            self._gaze_target = self._look_override
        elif self.config.glance and not self._talking and now >= self._next_glance:
            if self.rng.random() < 0.4:
                self._gaze_target = (0.0, 0.0)  # back to looking straight ahead
            else:
                self._gaze_target = (self._between(-0.7, 0.7), self._between(-0.4, 0.4))
            self._next_glance = now + self._between(self.config.glance_min_s,
                                                    self.config.glance_max_s)
            if self.on_glance:
                self.on_glance(*self._gaze_target)
        elif self._talking and self._look_override is None:
            self._gaze_target = (0.0, 0.0)  # look at you while talking

        step = min(1.0, dt * GAZE_SPEED)  # move part of the way each frame: quick, then settle
        for i in (0, 1):
            self._gaze[i] += (self._gaze_target[i] - self._gaze[i]) * step
            if abs(self._gaze_target[i] - self._gaze[i]) < 0.005:
                self._gaze[i] = self._gaze_target[i]  # snap, so a still face stays still

    def _talk_mouth(self, now: float) -> float:
        """How open the mouth is from talking: two waves that never quite line up,
        so it doesn't look like a metronome."""
        wave = (math.sin(now * 2 * math.pi * 3.1) + 0.6 * math.sin(now * 2 * math.pi * 4.7 + 1.3))
        return max(0.0, min(0.55, 0.22 + 0.22 * wave))

    def update(self, now: float | None = None) -> tuple[Expression, int]:
        """The face right now, and how many pixels breathing moves it."""
        now = self.clock() if now is None else now
        dt = max(0.0, now - self._last_update)
        self._last_update = now

        face = self._base(now)

        self._update_gaze(now, dt)
        look_x = max(-1.0, min(1.0, face.look_x + self._gaze[0]))
        look_y = max(-1.0, min(1.0, face.look_y + self._gaze[1]))

        eye_open = face.eye_open * (1 - self._blink_amount(now))

        target = 1.0 if self._talking else 0.0
        fade = dt / TALK_FADE_S if TALK_FADE_S > 0 else 1.0
        self._talk_level += max(-fade, min(fade, target - self._talk_level))
        mouth_open = face.mouth_open
        if self._talk_level > 0:
            mouth_open = max(mouth_open, self._talk_mouth(now) * self._talk_level)

        face = replace(face, look_x=look_x, look_y=look_y, eye_open=eye_open,
                       mouth_open=mouth_open)
        breath = self.config.breathe_px * math.sin((now - self._start) * 2 * math.pi / BREATH_S)
        return face, round(breath)

    # --- the drawing loop -----------------------------------------------------------
    def _draw(self, face: Expression, nudge: int) -> None:
        start = time.perf_counter()
        self.display.show(self.renderer.render(face, nudge))
        self.draw_seconds += time.perf_counter() - start

    async def run(self) -> None:
        """Draw frames until stop(). Skips frames identical to the last one."""
        loop = asyncio.get_running_loop()
        period = 1 / self.config.fps
        next_tick = loop.time()
        self._running = True
        while self._running:
            frame = self.update()
            if frame != self._last_drawn:
                # Drawing (~10 ms) and sending (~30 ms) happen on a worker thread, so
                # the mic, wake word and audio keep running meanwhile
                try:
                    await asyncio.to_thread(self._draw, *frame)
                except Exception as error:
                    # A broken screen must never stop July talking: say so once, stop drawing
                    self.report(f"[face] drawing failed, face stopped: {error}")
                    break
                self._last_drawn = frame
                self.frames_drawn += 1
            next_tick += period
            delay = next_tick - loop.time()
            if delay < 0:
                next_tick = loop.time()  # fell behind: carry on, don't rush to catch up
            await asyncio.sleep(max(0.0, delay))

    def stop(self) -> None:
        self._running = False
