"""PC preview: shows what July sees, with boxes on the faces he found.

Reuses the face's Tk window (companion/face/window.py) like the head preview does.
"""
from PIL import Image, ImageDraw

from companion.config import DisplayConfig
from companion.face.window import WindowDisplay
from companion.vision.camera import Frame
from companion.vision.detector import FoundFace

BOX = (80, 220, 255)       # soft cyan, like July's eyes
LANDMARK = (255, 120, 180)


def to_image(frame: Frame) -> Image.Image:
    """OpenCV's BGR array -> a Pillow RGB picture (reverse the colour axis)."""
    return Image.fromarray(frame[:, :, ::-1])


def draw_faces(image: Image.Image, faces: list[FoundFace], labels: list[str] | None = None) -> None:
    d = ImageDraw.Draw(image)
    for i, face in enumerate(faces):
        d.rectangle((face.x, face.y, face.x + face.w, face.y + face.h), outline=BOX, width=2)
        for px, py in face.landmarks:
            d.ellipse((px - 2, py - 2, px + 2, py + 2), fill=LANDMARK)
        label = labels[i] if labels else f"{face.score:.2f}"
        d.text((face.x, max(0, face.y - 14)), label, fill=BOX)


class VisionPreview:
    def __init__(self, width: int, height: int, scale: float = 1.0, title: str = "What July sees"):
        self.size = (round(width * scale), round(height * scale))
        self.window = WindowDisplay(
            DisplayConfig(driver="window", width=self.size[0], height=self.size[1],
                          shape="rect", window_scale=1),
            title=title, position=(40, 40 + 2 * 240 + 60))  # under the face window

    @property
    def open(self) -> bool:
        return self.window.open

    def show(self, image: Image.Image) -> None:
        if image.size != self.size:
            image = image.resize(self.size)
        self.window.show(image)

    def close(self) -> None:
        self.window.close()
