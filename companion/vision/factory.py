"""Pick and open July's camera from config.yaml (vision.driver)."""
import importlib.util
from collections.abc import Callable

from companion.config import VisionConfig
from companion.vision.camera import Camera, Frame, orient


class OrientedCamera:
    """Wraps any camera and turns/flips each picture to undo how the camera is mounted."""

    def __init__(self, camera: Camera, rotation: int = 0, hflip: bool = False, vflip: bool = False):
        self.camera, self.rotation, self.hflip, self.vflip = camera, rotation, hflip, vflip
        sideways = rotation in (90, 270)
        self.width = camera.height if sideways else camera.width
        self.height = camera.width if sideways else camera.height

    def read(self) -> Frame | None:
        frame = self.camera.read()
        if frame is None:
            return None
        return orient(frame, self.rotation, self.hflip, self.vflip)

    def close(self) -> None:
        self.camera.close()


def has_picamera2() -> bool:
    return importlib.util.find_spec("picamera2") is not None


def _open(driver: str, config: VisionConfig) -> Camera:
    # Imports inside each branch: the PC never loads Picamera2
    if driver == "picamera2":
        from companion.vision.picam import PiCamera

        return PiCamera(config.width, config.height)
    if driver == "webcam":
        from companion.vision.webcam import Webcam

        return Webcam(config.webcam_index, config.width, config.height)
    if driver == "files":
        from companion.vision.files import FileCamera

        return FileCamera(config.files_path, config.width, config.height, config.fps)
    raise ValueError(f"Unknown camera driver {driver!r}")


def make_camera(config: VisionConfig, report: Callable[[str], None] = print) -> Camera | None:
    """None = July can't see (vision off, driver none, or no camera found): he works without it."""
    if not config.enabled or config.driver in ("none", "memory"):
        return None  # memory cameras are made by tests themselves
    if config.driver == "auto":
        tries = (["picamera2"] if has_picamera2() else []) + ["webcam", "files"]
    else:
        tries = [config.driver]
    for driver in tries:
        try:
            camera = _open(driver, config)
        except Exception as error:
            report(f"[vision] {driver}: {error}")
            continue
        if config.driver == "auto":
            report(f"[vision] using {driver} ({camera.width}x{camera.height})")
        return OrientedCamera(camera, config.rotation, config.hflip, config.vflip)
    report("[vision] no camera; carrying on without vision")
    return None
