"""The Raspberry Pi Camera Module 3 through Picamera2 (Pi only).

Picamera2 comes from Raspberry Pi OS (`sudo apt install -y python3-picamera2`), not from pip,
because it is tied to the system's libcamera. A venv only sees it if it was made with
--system-site-packages (see README). Not tested yet: written before the camera was wired.
"""
from companion.vision.camera import Frame


class PiCamera:
    def __init__(self, width: int = 640, height: int = 480):
        from picamera2 import Picamera2  # imported here: the PC doesn't have it

        self._cam = Picamera2()
        # "RGB888" in libcamera's naming is stored blue-green-red in memory: exactly OpenCV's BGR
        config = self._cam.create_video_configuration(
            main={"size": (width, height), "format": "RGB888"},
            buffer_count=2)  # few buffers = the picture we get is fresh, not queued
        self._cam.configure(config)
        self._cam.start()
        self.width, self.height = width, height

    def read(self) -> Frame | None:
        return self._cam.capture_array("main")

    def close(self) -> None:
        self._cam.stop()
        self._cam.close()
