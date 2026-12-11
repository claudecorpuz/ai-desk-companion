"""Connects the face to the conversation: listens on the event bus and tells the
animator what to look like. The orchestrator never knows the face exists.

  idle       neutral, looking around; sleepy after face.sleepy_after_min quiet minutes
  wake word  a quick surprised flash
  listening  attentive eyes, looking at you
  thinking   the thinking face with dots
  speaking   the mood the brain picked, mouth moving
  after a reply, the mood lingers for HOLD_S before the face moves on
  a problem  a short sad look
  touched    (idle only) tap/double tap/long press -> face.touch_reactions; swipe -> eyes
             follow it; any touch wakes him from sleepy
"""
import asyncio
import time
from collections.abc import Callable

from companion.config import FaceConfig
from companion.events import (EventBus, FaceSeen, Problem, ReplyDone, ReplySentence, State,
                              StateChanged, Touched, WakeHeard)
from companion.face.animator import Animator

RECOGNISED_S = 2.0  # happy look when the camera recognises someone
HOLD_S = 2.0    # how long a reply's mood (or a problem's sad look) lingers
FLASH_S = 0.5   # how long the surprised look lasts after the wake word
TICK_S = 0.2    # how often timed changes are checked
SWIPE_LOOK_S = 1.0  # how long the eyes follow a swipe

# Where the eyes go for each swipe (look() takes -1..1; y grows downwards like the screen)
SWIPE_LOOKS = {"swipe_left": (-0.8, 0.0), "swipe_right": (0.8, 0.0),
               "swipe_up": (0.0, -0.8), "swipe_down": (0.0, 0.8)}


class FaceController:
    def __init__(self, bus: EventBus, animator: Animator, config: FaceConfig,
                 clock: Callable[[], float] = time.monotonic):
        self.animator, self.config, self.clock = animator, config, clock
        self.state: State | None = None
        self._reply_mood = "neutral"
        self._hold_until = 0.0                 # don't change the look before this time...
        self._pending: str | None = None       # ...then switch to this one
        self._sleepy_at: float | None = None
        self._look_until: float | None = None  # when a swipe's look is over
        self._running = False

        bus.subscribe(StateChanged, self._on_state)
        bus.subscribe(WakeHeard, self._on_wake)
        bus.subscribe(ReplySentence, self._on_sentence)
        bus.subscribe(ReplyDone, self._on_done)
        bus.subscribe(Problem, self._on_problem)
        bus.subscribe(Touched, self._on_touched)
        bus.subscribe(FaceSeen, self._on_face_seen)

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
    def _restart_sleepy_timer(self, now: float) -> None:
        minutes = self.config.sleepy_after_min
        self._sleepy_at = now + minutes * 60 if minutes > 0 else None

    def _on_state(self, event: StateChanged) -> None:
        self.state = event.state
        now = self.clock()
        self._look_until = None  # a new state decides where to look
        if event.state == State.IDLE:
            self.animator.set_talking(False)
            self.animator.look(None)  # free to glance around
            self._settle("neutral")
            self._restart_sleepy_timer(now)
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

    def _on_touched(self, event: Touched) -> None:
        # Only while idle: during a conversation the face is busy showing the conversation
        if self.state not in (None, State.IDLE):
            return
        now = self.clock()
        self._restart_sleepy_timer(now)  # someone's clearly there

        if event.gesture in SWIPE_LOOKS:
            self.animator.look(*SWIPE_LOOKS[event.gesture])
            self._look_until = now + SWIPE_LOOK_S
            self._settle("neutral")  # wakes him if he was sleepy, waits if a reaction shows
            return

        reaction = self.config.touch_reactions.get(event.gesture)
        if reaction is None:
            return
        self._show(reaction.mood, reaction.seconds)
        self._pending = "neutral"  # tick() goes back to neutral when the time is up

    def _on_face_seen(self, event: FaceSeen) -> None:
        """The camera sees someone. Idle only, like touches. Anyone keeps July awake; someone
        he knows gets a happy look (the spoken hello, if any, comes from the orchestrator)."""
        if self.state not in (None, State.IDLE):
            return
        self._restart_sleepy_timer(self.clock())
        if event.new and event.name is not None:
            self._show("happy", RECOGNISED_S)
            self._pending = "neutral"
        else:
            self._settle("neutral")  # wakes him if he was sleepy

    # --- timed changes ----------------------------------------------------------------
    def tick(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        if self._look_until is not None and now >= self._look_until:
            self.animator.look(None)  # back to glancing around
            self._look_until = None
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
