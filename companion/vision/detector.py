"""Find faces in a picture with YuNet (OpenCV's FaceDetectorYN).

YuNet is a tiny neural network (230 KB): ~8 ms for a 512x512 picture on the PC. For each face
it gives a box, five landmarks and a score (how sure it is). Recognising WHO it is comes later
(SFace, step 3); the landmarks are what SFace uses to line the face up first.
"""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from companion.vision.camera import Frame

# errors only: OpenCV 5 warns about its new graph engine on every model load
cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)


@dataclass(frozen=True)
class FoundFace:
    x: float          # box: top-left corner, width, height, in pixels
    y: float
    w: float
    h: float
    score: float      # 0..1, how sure YuNet is that this is a face
    landmarks: tuple[tuple[float, float], ...]  # right eye, left eye, nose tip, mouth right, mouth left
    raw: np.ndarray   # YuNet's own row of 15 numbers: SFace wants exactly this

    @property
    def centre(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2


class FaceDetector:
    def __init__(self, model: Path, score_threshold: float = 0.8):
        # The input size is set per picture in find(); 320x320 is just a starting value
        self._yunet = cv2.FaceDetectorYN.create(str(model), "", (320, 320), score_threshold)
        self._size: tuple[int, int] = (320, 320)

    def find(self, frame: Frame) -> list[FoundFace]:
        """All faces in the picture, biggest (= usually nearest) first."""
        h, w = frame.shape[:2]
        if (w, h) != self._size:  # YuNet must be told the picture size before detecting
            self._yunet.setInputSize((w, h))
            self._size = (w, h)
        _, rows = self._yunet.detect(frame)
        if rows is None:  # no faces: OpenCV gives None, not an empty array
            return []
        faces = [FoundFace(x=float(r[0]), y=float(r[1]), w=float(r[2]), h=float(r[3]),
                           score=float(r[14]),
                           landmarks=tuple((float(r[i]), float(r[i + 1])) for i in range(4, 14, 2)),
                           raw=r.copy())
                 for r in rows]
        return sorted(faces, key=lambda f: f.w * f.h, reverse=True)
