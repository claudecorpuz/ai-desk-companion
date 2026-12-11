"""Teach July a face: take several good shots, turn each into an embedding, average them.

Several shots (turn your head a little between them, change expression) make the average
cover how you really look, not one exact pose. Only a clear, single, big-enough face counts:
two people in the picture would mix them up.
"""
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from companion.vision.camera import Camera, Frame
from companion.vision.detector import FaceDetector, FoundFace
from companion.vision.files import IMAGE_TYPES
from companion.vision.matching import cosine_similarity
from companion.vision.recognizer import FaceRecognizer, average

MIN_SCORE = 0.9       # YuNet must be very sure
MIN_WIDTH = 0.12      # the face at least 12% of the picture's width (not a tiny far-away face)
SHOT_GAP_S = 0.4      # time between shots from a camera, so they differ a little


def good_shot(faces: list[FoundFace], frame_width: int) -> FoundFace | None:
    """The face to enrol, or None if this picture won't do (no face, two faces, small, unsure)."""
    if len(faces) != 1:
        return None
    face = faces[0]
    if face.score < MIN_SCORE or face.w < MIN_WIDTH * frame_width:
        return None
    return face


def consistency(embeddings: list[np.ndarray], mean: np.ndarray) -> float:
    """The least similar shot compared with the average: low (< ~0.6) = a bad shot crept in."""
    return min(cosine_similarity(e, mean) for e in embeddings)


def from_camera(camera: Camera, detector: FaceDetector, recognizer: FaceRecognizer,
                shots: int, on_frame: Callable[[Frame, list[FoundFace], int], bool] | None = None,
                clock=time.monotonic) -> list[np.ndarray]:
    """Shots from a live camera. on_frame(frame, faces, taken) draws the preview and returns
    False to stop early (window closed)."""
    taken: list[np.ndarray] = []
    last = -SHOT_GAP_S
    while len(taken) < shots:
        frame = camera.read()
        if frame is None:
            time.sleep(0.05)
            continue
        faces = detector.find(frame)
        face = good_shot(faces, frame.shape[1])
        if face is not None and clock() - last >= SHOT_GAP_S:
            taken.append(recognizer.embed(frame, face))
            last = clock()
        if on_frame is not None and not on_frame(frame, faces, len(taken)):
            break
    return taken


def from_folder(folder: Path, detector: FaceDetector, recognizer: FaceRecognizer,
                report: Callable[[str], None] = print) -> list[np.ndarray]:
    """Shots from photos (e.g. from a phone). Photos without one clear face are skipped."""
    taken = []
    for path in sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in IMAGE_TYPES):
        frame = cv2.imread(str(path))
        if frame is None:
            report(f"  {path.name}: can't read it, skipped")
            continue
        h, w = frame.shape[:2]
        if max(w, h) > 1280:  # phone photos are huge; faces are found just as well smaller
            scale = 1280 / max(w, h)
            frame = cv2.resize(frame, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
        face = good_shot(detector.find(frame), frame.shape[1])
        if face is None:
            report(f"  {path.name}: no single clear face, skipped")
            continue
        taken.append(recognizer.embed(frame, face))
        report(f"  {path.name}: ok")
    return taken


def summarise(embeddings: list[np.ndarray]) -> tuple[np.ndarray, float]:
    mean = average(embeddings)
    return mean, consistency(embeddings, mean)
