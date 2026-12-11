"""Connects the camera to the rest of July, like FaceController and HeadController do: it looks,
decides, and publishes events. Nobody calls it, and it calls nobody.

Each round, in a worker thread (slow, and must not hold up the voice):
    read a picture -> turn it upright by the head's lean -> find faces -> now and then, who is
    the biggest one?
Then, back on the event loop (where the bus lives):
    a face appeared        -> FaceSeen(name, x, y, new=True)
    recognised later       -> FaceSeen again with the name (new=True)
    still there            -> FaceSeen(new=False) every still_here_s (keeps July awake)
    gone for lost_after_s  -> FaceLost
    off-centre             -> LookAt, unless July is thinking (he looks aside then)
    someone he knows, idle, not greeted for greet_every_min -> Greet(name)

Recognition only runs on the biggest face, at most every recognise_every_s: SFace is the slow
part. Once a face has a name, a later 'stranger' (turned side-on, half covered) doesn't take the
name away while the face stays in view; only a different known name replaces it.
"""
import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from companion.config import VisionConfig
from companion.events import EventBus, FaceLost, FaceSeen, Greet, LookAt, State, StateChanged
from companion.vision.camera import Camera
from companion.vision.detector import FaceDetector, FoundFace
from companion.vision.geometry import to_look_at, unlean
from companion.vision.matching import best_match


@dataclass
class Sighting:
    """What one round of looking found."""
    faces: list[FoundFace]
    width: int
    height: int
    checked: bool = False                  # did this round try to recognise the biggest face?
    name: str | None = None                # who it was (None = stranger), if checked
    similarity: float = 0.0
    timestamp: float = field(default_factory=time.monotonic)


class VisionController:
    def __init__(self, bus: EventBus, camera: Camera, detector: FaceDetector, config: VisionConfig,
                 recognizer=None, known: dict | None = None,
                 lean: Callable[[], float] = lambda: 0.0,
                 clock: Callable[[], float] = time.monotonic,
                 report: Callable[[str], None] = print):
        self.bus, self.camera, self.detector, self.config = bus, camera, detector, config
        self.recognizer, self.known = recognizer, known or {}
        self.lean, self.clock, self.report = lean, clock, report
        self.state: State | None = None
        self.present = False          # is a face in view (allowing lost_after_s of gaps)?
        self.name: str | None = None  # who the biggest face is, once known
        self._last_seen = 0.0
        self._last_checked = -1e9
        self._last_told = 0.0         # when FaceSeen was last sent
        self._greeted: dict[str, float] = {}
        self._want_greet: str | None = None  # recognised while busy: greet once idle
        self._running = False
        bus.subscribe(StateChanged, self._on_state)

    # --- the slow part: runs in a worker thread -------------------------------------------
    def look_once(self, recognise: bool) -> Sighting | None:
        frame = self.camera.read()
        if frame is None:
            return None
        lean = self.lean() * self.config.lean_correction
        if lean:
            frame = unlean(frame, lean)
        faces = self.detector.find(frame)
        sighting = Sighting(faces, frame.shape[1], frame.shape[0], timestamp=self.clock())
        if recognise and faces and self.recognizer is not None:
            embedding = self.recognizer.embed(frame, faces[0])
            sighting.name, sighting.similarity = best_match(embedding, self.known,
                                                            self.config.match_threshold)
            sighting.checked = True
        return sighting

    def due_to_recognise(self, now: float) -> bool:
        return now - self._last_checked >= self.config.recognise_every_s

    # --- deciding: runs on the event loop -------------------------------------------------
    def update(self, sighting: Sighting) -> None:
        now = sighting.timestamp
        if sighting.checked:
            self._last_checked = now
        if not sighting.faces:
            if self.present and now - self._last_seen >= self.config.lost_after_s:
                self.present, self.name, self._want_greet = False, None, None
                self.bus.publish(FaceLost())
            return

        x, y = to_look_at(*sighting.faces[0].centre, sighting.width, sighting.height)
        self._last_seen = now
        was_present = self.present
        self.present = True
        renamed = sighting.checked and sighting.name is not None and sighting.name != self.name
        if renamed:
            self.name = sighting.name
        if not was_present or renamed:
            self._tell(FaceSeen(self.name, x, y, new=True), now)
            if renamed:
                self._maybe_greet(self.name, now)
        elif now - self._last_told >= self.config.still_here_s:
            self._tell(FaceSeen(self.name, x, y, new=False), now)

        if (self.config.follow and self.state != State.THINKING
                and max(abs(x), abs(y)) > self.config.follow_deadband):
            self.bus.publish(LookAt(x, y, tuple(self.config.fov_deg)))

        if self._want_greet and self.state in (None, State.IDLE):
            self._maybe_greet(self._want_greet, now)

    def _tell(self, event: FaceSeen, now: float) -> None:
        self._last_told = now
        self.bus.publish(event)

    def _maybe_greet(self, name: str, now: float) -> None:
        if not self.config.greet:
            return
        last = self._greeted.get(name)
        if last is not None and now - last < self.config.greet_every_min * 60:
            self._want_greet = None
            return
        if self.state not in (None, State.IDLE):
            self._want_greet = name  # mid-conversation: say hello once it's over, if still here
            return
        self._greeted[name] = now
        self._want_greet = None
        self.bus.publish(Greet(name))

    def _on_state(self, event: StateChanged) -> None:
        self.state = event.state
        if event.state == State.IDLE and self._want_greet and self.present:
            self._maybe_greet(self._want_greet, self.clock())

    # --- the loop -------------------------------------------------------------------------
    async def run(self) -> None:
        self._running = True
        gap = 1 / self.config.fps
        failures = 0
        while self._running:
            started = self.clock()
            try:
                sighting = await asyncio.to_thread(self.look_once, self.due_to_recognise(started))
                failures = 0
            except Exception as error:
                failures += 1
                if failures == 1:  # say it once, not ten times a second
                    self.report(f"[vision] {error}")
                await asyncio.sleep(min(10.0, gap * 2 ** failures))
                continue
            if sighting is not None:
                self.update(sighting)
            await asyncio.sleep(max(0.0, gap - (self.clock() - started)))

    def stop(self) -> None:
        self._running = False
