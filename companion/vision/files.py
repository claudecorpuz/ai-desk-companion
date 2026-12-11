"""A pretend camera that plays pictures from a folder, or a video file, round and round.

So vision can be built and tested on a PC with no camera: put photos (or a phone video of you
moving about) in vision.files_path. Each picture is shown for 1/fps seconds' worth of reads.
"""
import time
from pathlib import Path

import cv2

from companion.vision.camera import Frame

IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _fit(frame: Frame, width: int, height: int) -> Frame:
    """Shrink a big photo so its longer side fits the camera size (phone photos are huge)."""
    h, w = frame.shape[:2]
    scale = min(width / w, height / h, 1.0)
    if scale < 1.0:
        frame = cv2.resize(frame, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    return frame


class FileCamera:
    def __init__(self, path: Path, width: int = 640, height: int = 480, fps: float = 10,
                 seconds_per_picture: float = 2.0, clock=time.monotonic):
        self.path = Path(path)
        self.width, self.height, self.fps = width, height, fps
        self.seconds_per_picture = seconds_per_picture
        self.clock = clock
        self._video: cv2.VideoCapture | None = None
        self._pictures: list[Frame] = []
        if self.path.is_dir():
            files = sorted(p for p in self.path.iterdir() if p.suffix.lower() in IMAGE_TYPES)
            for file in files:
                frame = cv2.imread(str(file))
                if frame is not None:  # skip anything OpenCV can't read
                    self._pictures.append(_fit(frame, width, height))
            if not self._pictures:
                raise FileNotFoundError(f"No pictures in {self.path} (jpg, png, bmp, webp)")
        elif self.path.is_file():
            self._video = cv2.VideoCapture(str(self.path))
            if not self._video.isOpened():
                raise OSError(f"Can't open the video {self.path}")
        else:
            raise FileNotFoundError(f"{self.path} doesn't exist")
        self._started = clock()

    def read(self) -> Frame | None:
        if self._video is not None:
            ok, frame = self._video.read()
            if not ok:  # end of the video: start again
                self._video.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._video.read()
            return _fit(frame, self.width, self.height) if ok else None
        # Pictures: change every few seconds, like someone holding up photos
        index = int((self.clock() - self._started) / self.seconds_per_picture)
        return self._pictures[index % len(self._pictures)]

    def close(self) -> None:
        if self._video is not None:
            self._video.release()
