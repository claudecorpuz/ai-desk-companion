"""A USB webcam through OpenCV: for the PC (and any board without the Pi camera)."""
import sys

import cv2

from companion.vision.camera import Frame


class Webcam:
    def __init__(self, index: int = 0, width: int = 640, height: int = 480):
        # On Windows the DirectShow backend opens much faster than the default
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        self._cap = cv2.VideoCapture(index, backend)
        if not self._cap.isOpened():
            raise OSError(f"No webcam at index {index}")
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # always the newest picture, not an old one
        # The camera may not do the size we asked for: report what it really gives
        self.width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    def read(self) -> Frame | None:
        ok, frame = self._cap.read()
        return frame if ok else None

    def close(self) -> None:
        self._cap.release()
