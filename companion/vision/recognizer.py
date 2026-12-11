"""Recognise faces with SFace (OpenCV's FaceRecognizerSF), and keep the faces July knows.

SFace needs the face lined up first: alignCrop uses YuNet's five landmarks to rotate and scale
the face to a standard 112x112 picture (eyes level, same size every time). Then feature()
turns it into 128 numbers. Comparing those numbers is matching.py (your exercise).

Known faces live in vision.faces_dir as <name>.npy, one averaged embedding per person.
They are biometric data: git-ignored (data/), never sent anywhere, deleted with `forget`.
"""
from pathlib import Path

import cv2
import numpy as np

from companion.vision.camera import Frame
from companion.vision.detector import FoundFace


class FaceRecognizer:
    def __init__(self, model: Path):
        self._sface = cv2.FaceRecognizerSF.create(str(model), "")

    def embed(self, frame: Frame, face: FoundFace) -> np.ndarray:
        """128 numbers that describe this face, shape (128,)."""
        aligned = self._sface.alignCrop(frame, face.raw)
        return self._sface.feature(aligned).reshape(-1).copy()  # SFace gives shape (1, 128)


def average(embeddings: list[np.ndarray]) -> np.ndarray:
    """One embedding from several shots of the same person. Each is scaled to length 1 first,
    so a shot with a 'longer' arrow doesn't count more than the others; only directions matter."""
    unit = [e / np.linalg.norm(e) for e in embeddings]
    return np.mean(unit, axis=0).astype(np.float32)


class KnownFaces:
    """The people July knows: name -> embedding, saved as one .npy file each."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def load(self) -> dict[str, np.ndarray]:
        if not self.folder.is_dir():
            return {}
        return {p.stem: np.load(p) for p in sorted(self.folder.glob("*.npy"))}

    def save(self, name: str, embedding: np.ndarray) -> Path:
        if not name.replace("_", "").replace("-", "").isalnum():
            raise ValueError(f"Use letters, digits, - or _ for the name, not {name!r}")
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{name.lower()}.npy"
        np.save(path, embedding)
        return path

    def forget(self, name: str) -> bool:
        path = self.folder / f"{name.lower()}.npy"
        if path.exists():
            path.unlink()
            return True
        return False
