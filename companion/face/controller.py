"""Connects the face to the conversation: listens on the event bus and tells the
animator what to look like. The orchestrator never knows the face exists.

  idle       neutral, looking around; sleepy after face.sleepy_after_min quiet minutes
  wake word  a quick surprised flash
  listening  attentive eyes, looking at you
  thinking   the thinking face with dots
  speaking   the mood the brain picked, mouth moving
  after a reply, the mood lingers for HOLD_S before the face moves on
  a problem  a short sad look
"""
import asyncio
import time
from collections.abc import Callable

from companion.config import FaceConfig
from companion.events import (EventBus, Problem, ReplyDone, ReplySentence, State,
                              StateChanged, WakeHeard)
from companion.face.animator import Animator

HOLD_S = 2.0    # how long a reply's mood (or a problem's sad look) lingers
FLASH_S = 0.5   # how long the surprised look lasts after the wake word
TICK_S = 0.2    # how often timed changes are checked


class FaceController:
    def __init__(self, bus: EventBus, animator: Animator, config: FaceConfig,
                 clock: Callable[[], float] = time.monotonic):
        self.animator, self.config, self.clock = animator, config, clock
        self.state: State | None = None
        self._reply_mood = "neutral"
        self._hold_until = 0.0                 # don't change the look before this time...
        self._pending: str | None = None       # ...then switch to this one
        self._sleepy_at: float | None = None
        self._running = False

        bus.subscribe(StateChanged, self._on_state)
        bus.subscribe(WakeHeard, self._on_wake)
        bus.subscribe(ReplySentence, self._on_sentence)
        bus.subscribe(ReplyDone, self._on_done)
        bus.subscribe(Problem, self._on_problem)

    # --- two ways to change the look ------------------------------------------------
    def _show(self, mood: str, hold_s: float = 0.0) -> None:
        """Change now, and keep it for at least hold_s."""
        self.animator.set_mood(mood)
        self._hold_until = self.clock() + hold_s
        self._pending = None

    def _settle(self, mood: str) -> None:
        """Change once the current look's hold time is over."""
        if self.clock() >= self._hold_until:
            self.animator.set_mood(mood)
            self._pending = None
        else:
            self._pending = mood

    # --- event handlers (called by the bus; must return quickly) --------------------
    def _on_state(self, event: StateChanged) -> None:
        self.state = event.state
        now = self.clock()
        if event.state == State.IDLE:
            self.animator.set_talking(False)
            self.animator.look(None)  # free to glance around
            self._settle("neutral")
            minutes = self.config.sleepy_after_min
            self._sleepy_at = now + minutes * 60 if minutes > 0 else None
            return

        self._sleepy_at = None
        self.animator.look(0.0, 0.0)  # look at you
        if event.state == State.LISTENING:
            self.animator.set_talking(False)
            self._settle("listening")
        elif event.state == State.THINKING:
            self.animator.set_talking(False)
            self._show("thinking")  # you've finished talking: no reason to wait
        elif event.state == State.SPEAKING:
            self.animator.set_talking(True)
            self._show(self._reply_mood)

    def _on_wake(self, event: WakeHeard) -> None:
        self._show("surprised", FLASH_S)

    def _on_sentence(self, event: ReplySentence) -> None:
        # Sentences arrive while July is still thinking; the mood shows once he speaks
        self._reply_mood = event.mood
        if self.state == State.SPEAKING:
            self.animator.set_mood(event.mood)

    def _on_done(self, event: ReplyDone) -> None:
        self.animator.set_talking(False)
        if not event.ignored:
            self._hold_until = self.clock() + HOLD_S  # let the mood linger
        self._reply_mood = "neutral"

    def _on_problem(self, event: Problem) -> None:
        self.animator.set_talking(False)
        self._show("sad", HOLD_S)

    # --- timed changes ----------------------------------------------------------------
    def tick(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        if self._pending and now >= self._hold_until:
            self.animator.set_mood(self._pending)
            self._pending = None
        if self._sleepy_at is not None and now >= self._sleepy_at and self._pending is None:
            self.animator.set_mood("sleepy")
            self._sleepy_at = None

    async def run(self) -> None:
        self._running = True
        while self._running:
            self.tick()
            await asyncio.sleep(TICK_S)

    def stop(self) -> None:
        self._running = False
