"""Touch: anything that can tell July he's been tapped.

Same idea as Display: the rest of the app only talks to the Touch protocol, so the
round screen's CST816S chip, mouse clicks in the PC window and the test fake are
interchangeable.
"""
import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class Gesture(Enum):
    TAP = "tap"
    DOUBLE_TAP = "double_tap"
    LONG_PRESS = "long_press"
    SWIPE_UP = "swipe_up"
    SWIPE_DOWN = "swipe_down"
    SWIPE_LEFT = "swipe_left"
    SWIPE_RIGHT = "swipe_right"


@dataclass(frozen=True)
class TouchEvent:
    gesture: Gesture
    x: int  # where, in screen pixels (0,0 = top-left of the picture July shows)
    y: int


OnTouch = Callable[[TouchEvent], None]


class Touch(Protocol):
    def start(self, on_touch: OnTouch) -> None:
        """Begin reporting gestures. on_touch runs on the driver's own thread (not the
        asyncio loop): keep it short, or hand the event over with call_on_loop()."""
        ...

    def close(self) -> None:
        """Stop reporting and let go of the hardware."""
        ...


class MemoryTouch:
    """For tests: you 'touch' it by calling press()."""

    def __init__(self):
        self.on_touch: OnTouch | None = None
        self.closed = False

    def start(self, on_touch: OnTouch) -> None:
        self.on_touch = on_touch

    def press(self, gesture: Gesture, x: int = 120, y: int = 120) -> None:
        if self.on_touch and not self.closed:
            self.on_touch(TouchEvent(gesture, x, y))

    def close(self) -> None:
        self.closed = True


class RepeatFilter:
    """Lets one report through per gesture, however often the chip repeats it.

    The CST816T rings the doorbell every ~12 ms while a finger keeps swiping or
    holding. A report counts as a repeat when it's the same gesture as the last one
    and arrives within gap_s of it. The window slides, so a 3-second hold stays one
    long press, while two separate swipes ~0.3 s apart still count as two.
    """

    def __init__(self, gap_s: float = 0.15):
        self.gap_s = gap_s
        self._last: Gesture | None = None
        self._last_at = float("-inf")

    def fresh(self, gesture: Gesture, now: float) -> bool:
        repeat = gesture is self._last and now - self._last_at < self.gap_s
        self._last, self._last_at = gesture, now
        return not repeat


def call_on_loop(loop: asyncio.AbstractEventLoop, on_touch: OnTouch) -> OnTouch:
    """Wrap on_touch so it runs on the asyncio loop instead of the driver's thread.

    Like Dispatcher.Invoke in WPF or SynchronizationContext.Post in C#: asyncio objects
    (queues, the event bus) may only be touched from the loop's own thread.
    """
    def hand_over(event: TouchEvent) -> None:
        loop.call_soon_threadsafe(on_touch, event)

    return hand_over


# Swipe directions as arrows (x right, y down, like screen pixels), for rotating them
_ARROWS = {Gesture.SWIPE_UP: (0, -1), Gesture.SWIPE_DOWN: (0, 1),
           Gesture.SWIPE_LEFT: (-1, 0), Gesture.SWIPE_RIGHT: (1, 0)}
_FROM_ARROW = {arrow: gesture for gesture, arrow in _ARROWS.items()}


def unrotate(event: TouchEvent, rotation: int, width: int, height: int) -> TouchEvent:
    """Panel coordinates -> picture coordinates.

    display.rotation turns the picture clockwise to match how the screen is mounted.
    The touch panel is glued to the screen, so it reports positions in the panel's own
    frame; turning them back anticlockwise by the same amount gives the picture's frame.
    """
    x, y = event.x, event.y
    if rotation == 90:
        x, y = y, height - 1 - x
    elif rotation == 180:
        x, y = width - 1 - x, height - 1 - y
    elif rotation == 270:
        x, y = width - 1 - y, x
    gesture = event.gesture
    if gesture in _ARROWS:
        dx, dy = _ARROWS[gesture]
        turns = rotation // 90
        for _ in range(turns):        # an arrow turned 90° anticlockwise: (dx, dy) -> (dy, -dx)
            dx, dy = dy, -dx
        gesture = _FROM_ARROW[(dx, dy)]
    return TouchEvent(gesture, x, y)
