"""From pixels to where the head should look, and undoing the head's lean.

Picture coordinates: (0, 0) is the top-left pixel, x grows to the right, y grows DOWN
(like a C# Bitmap or an HTML canvas). The camera looks out of July's face, so with no flip
the picture's left is July's left.

LookAt (events.py) wants -1..1 across the picture with x + = July's right, y + = up:

    x = (px - width/2) / (width/2)      left edge -1, middle 0, right edge +1
    y = (height/2 - py) / (height/2)    top +1, bottom -1 (flipped: picture y grows down)
"""
import cv2
import numpy as np

from companion.vision.camera import Frame


def to_look_at(px: float, py: float, width: int, height: int) -> tuple[float, float]:
    """A point in the picture -> LookAt's -1..1 (x + = July's right, y + = up), clamped."""
    half_w, half_h = width / 2, height / 2
    x = (px - half_w) / half_w
    y = (half_h - py) / half_h
    return max(-1.0, min(1.0, x)), max(-1.0, min(1.0, y))


def unlean(frame: Frame, lean_deg: float) -> Frame:
    """Turn the picture back upright when the head leans (head.tilt_mode: roll).

    When July leans to HIS right (tilt +), the camera turns clockwise as seen from behind him,
    so the room appears turned anticlockwise in the picture. Turning the picture clockwise by
    the same angle puts it back. OpenCV's angle + = anticlockwise, hence the minus.
    (vision.lean_correction: 1 = this, -1 = the other way if the Pi shows it backwards, 0 = off)

    The corners that turn out of view are filled black; at +-10 degrees that's a sliver.
    """
    if abs(lean_deg) < 0.5:  # not worth the work
        return frame
    h, w = frame.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), -lean_deg, 1.0)
    return cv2.warpAffine(frame, matrix, (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))


def pan_window(frame: Frame, pan_deg: float, fov_deg: float, keep: float = 0.6) -> Frame:
    """PC demo only: pretend the camera turns with the head by cutting a narrower window out of
    a fixed webcam's picture and sliding it as the head pans (pan + = July's right = the
    picture's right). keep = the window's width as a share of the whole picture."""
    h, w = frame.shape[:2]
    win = int(w * keep)
    centre = w / 2 + pan_deg / fov_deg * w  # degrees -> pixels across the full picture
    left = int(np.clip(centre - win / 2, 0, w - win))
    return np.ascontiguousarray(frame[:, left:left + win])
