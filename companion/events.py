from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum


class State(Enum):
    IDLE = "idle"            # waiting for the wake word
    LISTENING = "listening"  # streaming what you say to speech-to-text
    THINKING = "thinking"    # waiting for the brain's first sentence
    SPEAKING = "speaking"    # playing the reply


# Events: small records of "something happened". Anything can subscribe to them
# (console log now; the face, head and health page later) without the
# orchestrator knowing who's listening.

@dataclass
class StateChanged:
    state: State


@dataclass
class WakeHeard:
    score: float


@dataclass
class HeardNothing:
    """Listening ended without words. Not a problem (often nobody spoke), but the note says why."""
    audio_seconds: float
    note: str = ""


@dataclass
class UserSaid:
    text: str
    language: str
    via: str  # "wake" (after the wake word) or "follow_up" (no wake word needed)


@dataclass
class ReplySentence:
    text: str
    mood: str
    lang: str


@dataclass
class ReplyDone:
    mood: str
    ignored: bool


@dataclass
class Touched:
    gesture: str  # "tap", "double_tap", "long_press", "swipe_up/down/left/right"
    x: int        # where, in screen pixels
    y: int


@dataclass
class Glanced:
    """The face's eyes picked somewhere to glance (idle). The head turns along with them.
    x, y = -1..1 on the screen as you look at it: x + = your right, y + = down."""
    x: float
    y: float


@dataclass
class LookAt:
    """Something to look at, as seen by the camera (Phase 5): x, y = -1..1 across the
    picture (x + = July's right, y + = up); x None = lost it. fov_deg = the camera's angle of
    view (width, height) in degrees, so the head knows how far -1..1 really is."""
    x: float | None
    y: float = 0.0
    fov_deg: tuple[float, float] = (66.0, 41.0)  # Camera Module 3 (standard lens)


@dataclass
class FaceSeen:
    """The camera sees a face (Phase 5). Sent when one appears (new=True), when it's recognised
    later (new=True again, now with a name), and every vision.still_here_s while it stays
    (new=False), so July doesn't nod off in front of you. name None = a stranger (or not
    recognised yet); x, y = where, as in LookAt."""
    name: str | None
    x: float
    y: float
    new: bool = True


@dataclass
class FaceLost:
    """No face for vision.lost_after_s."""


@dataclass
class Greet:
    """Vision would like July to say hello to someone he knows (he only does if idle)."""
    name: str


@dataclass
class Problem:
    where: str
    message: str


class EventBus:
    """Publish/subscribe: like C# events, but nobody needs a reference to anybody."""

    def __init__(self):
        self._handlers: dict[type, list[Callable]] = defaultdict(list)

    def subscribe(self, event_type: type, handler: Callable) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: object) -> None:
        for handler in self._handlers[type(event)]:
            try:
                handler(event)
            except Exception as error:
                # One broken listener (say, the face) must never stop July talking
                print(f"[bus] a {type(event).__name__} handler failed: {error}")
