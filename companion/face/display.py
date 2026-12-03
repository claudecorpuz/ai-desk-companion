from typing import Literal, Protocol

from PIL import Image

Shape = Literal["round", "rect"]


class Display(Protocol):
    """Anything that can show July's face: the round LCD, a PC window, a test fake.

    The face code only ever talks to this, so a new screen means a new driver,
    not a new face. Like a C# interface; Protocol means a class counts as a
    Display just by having these members (no "implements" needed).
    """

    width: int
    height: int
    shape: Shape

    def show(self, image: Image.Image) -> None:
        """Put a whole frame on the screen. Blocks until it's sent (call it from a thread)."""
        ...

    def set_brightness(self, percent: float) -> None:
        """Backlight, 0 (off) to 100 (full)."""
        ...

    def close(self) -> None:
        """Blank the screen and let go of the hardware."""
        ...


class MemoryDisplay:
    """Keeps the frames instead of showing them: for tests, or to save a PNG."""

    def __init__(self, width: int = 240, height: int = 240, shape: Shape = "round"):
        self.width, self.height, self.shape = width, height, shape
        self.frames: list[Image.Image] = []
        self.brightness = 100.0
        self.closed = False

    def show(self, image: Image.Image) -> None:
        self.frames.append(image.copy())

    def set_brightness(self, percent: float) -> None:
        self.brightness = percent

    def close(self) -> None:
        self.closed = True
