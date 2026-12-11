"""What July sees through: the Pi camera, a webcam, pictures from a folder, or a test fake.

A frame is a numpy array of shape (height, width, 3), uint8, in BGR order (blue, green, red):
OpenCV's own order, so frames go straight into the face finder. Pillow and the screen use RGB;
convert with frame[:, :, ::-1] (reverse the last axis) when showing one.
"""
from typing import Protocol

import numpy as np

Frame = np.ndarray


class Camera(Protocol):
    """Anything July can see through. Like Display and Servos: the rest of the app only talks
    to this, so a new camera means a new driver."""

    width: int
    height: int

    def read(self) -> Frame | None:
        """The newest picture, or None if there isn't one right now. Blocks briefly
        (call it from a thread)."""
        ...

    def close(self) -> None:
        """Let go of the camera."""
        ...


class MemoryCamera:
    """Hands out frames from a list, round and round: for tests."""

    def __init__(self, frames: list[Frame], loop: bool = True):
        if not frames:
            raise ValueError("MemoryCamera needs at least one frame")
        self.frames, self.loop = frames, loop
        self.height, self.width = frames[0].shape[:2]
        self._next = 0
        self.closed = False

    def read(self) -> Frame | None:
        if self.closed or (self._next >= len(self.frames) and not self.loop):
            return None
        frame = self.frames[self._next % len(self.frames)]
        self._next += 1
        return frame

    def close(self) -> None:
        self.closed = True


def orient(frame: Frame, rotation: int = 0, hflip: bool = False, vflip: bool = False) -> Frame:
    """Turn and flip a picture to undo how the camera is mounted (config: vision.rotation,
    hflip, vflip). np.rot90 turns anticlockwise, so -k turns clockwise."""
    if rotation:
        frame = np.rot90(frame, -(rotation // 90))
    if hflip:
        frame = frame[:, ::-1]
    if vflip:
        frame = frame[::-1]
    return np.ascontiguousarray(frame)  # OpenCV wants the pixels in one tidy block
