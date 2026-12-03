"""Expression -> picture. Everything is measured in face units: 0..1 across the
face, so the same code fits any screen size (240 round today, something else later).

To get smooth edges, the face is drawn `quality` times bigger and then shrunk:
Pillow's shapes have jagged edges, and shrinking averages them away.
"""
import math
from dataclasses import dataclass

from PIL import Image, ImageDraw

from companion.face.expression import Expression

Colour = tuple[int, int, int]


@dataclass(frozen=True)
class Palette:
    background: Colour = (8, 10, 16)
    eyes: Colour = (150, 230, 255)       # soft cyan
    shine: Colour = (255, 255, 255)      # the sparkle in each eye
    mouth: Colour = (150, 230, 255)
    mouth_inside: Colour = (255, 120, 150)
    blush: Colour = (255, 110, 150)
    heart: Colour = (255, 90, 130)


class FaceRenderer:
    def __init__(self, width: int, height: int, palette: Palette = Palette(), quality: int = 2):
        self.width, self.height = width, height
        self.palette = palette
        self.quality = quality
        self.size = min(width, height) * quality  # pixels per face unit, while drawing big
        self._dy = 0.0  # whole-face nudge up/down (breathing), in face units

    # --- helpers: face units -> pixels on the big canvas ---------------------------
    def _x(self, u: float) -> float:
        return (self.width * self.quality - self.size) / 2 + u * self.size

    def _y(self, u: float) -> float:
        return (self.height * self.quality - self.size) / 2 + (u + self._dy) * self.size

    def _px(self, u: float) -> float:
        return u * self.size

    def _round_line(self, d: ImageDraw.ImageDraw, a, b, width: float, colour: Colour) -> None:
        """A thick line with rounded ends (Pillow's own ends are square)."""
        w = self._px(width)
        (x1, y1), (x2, y2) = (self._x(a[0]), self._y(a[1])), (self._x(b[0]), self._y(b[1]))
        d.line((x1, y1, x2, y2), fill=colour, width=round(w))
        for x, y in ((x1, y1), (x2, y2)):
            d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=colour)

    # --- the face --------------------------------------------------------------------
    def render(self, e: Expression, nudge_px: int = 0) -> Image.Image:
        """Draw e. nudge_px moves the whole face down (negative = up), in screen pixels."""
        self._dy = nudge_px / min(self.width, self.height)
        big = Image.new("RGB", (self.width * self.quality, self.height * self.quality),
                        self.palette.background)
        d = ImageDraw.Draw(big)
        gaze_x, gaze_y = e.look_x * 0.045, e.look_y * 0.035  # the eyes move a little
        for side in (-1, 1):  # -1 = left eye, 1 = right eye (as you look at July)
            self._eye(d, e, 0.5 + side * 0.17 + gaze_x, 0.44 + gaze_y)
            self._brow(d, e, side, 0.5 + side * 0.17 + gaze_x * 0.5, 0.44 + gaze_y * 0.5)
        if e.blush > 0.01:
            big = self._blush(big, e)
            d = ImageDraw.Draw(big)
        self._mouth(d, e)
        if e.extra:
            self._extra(d, e.extra)
        return big.resize((self.width, self.height), Image.Resampling.LANCZOS)

    def _eye(self, d, e: Expression, cx: float, cy: float) -> None:
        w = 0.13 * e.eye_size
        full_h = 0.20 * e.eye_size
        if e.eye_open < 0.25:
            # Nearly shut: a soft downward curve, like a sleeping eye (a flat dash looked
            # like a second pair of eyebrows)
            depth = 0.03 + 0.05 * e.eye_open
            box = (self._x(cx - w / 2), self._y(cy - depth), self._x(cx + w / 2), self._y(cy + depth))
            d.arc(box, 0, 180, fill=self.palette.eyes, width=round(self._px(0.024)))
            return
        h = full_h * e.eye_open
        box = (self._x(cx - w / 2), self._y(cy - h / 2), self._x(cx + w / 2), self._y(cy + h / 2))
        d.rounded_rectangle(box, radius=self._px(min(w, h) / 2), fill=self.palette.eyes)

        if e.eye_happy > 0.01:
            # Cover the bottom of the eye with a background-coloured shape rising from
            # below: what's left is an upside-down U, the ^ of a smiling eye.
            cut_top = cy + h / 2 - h * 0.75 * e.eye_happy
            # Same width as the eye, so what's left is an even-thickness crescent
            cut = (self._x(cx - w * 0.56), self._y(cut_top), self._x(cx + w * 0.56),
                   self._y(cut_top + h * 1.1))
            d.ellipse(cut, fill=self.palette.background)

        if e.eye_open > 0.5 and e.eye_happy < 0.5:  # sparkle only on open, round eyes
            r = self._px(0.022 * e.eye_size)
            sx, sy = self._x(cx + w * 0.18), self._y(cy - h * 0.22)
            d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=self.palette.shine)

    def _brow(self, d, e: Expression, side: int, cx: float, eye_cy: float) -> None:
        y = eye_cy - 0.20 * e.eye_size / 2 - 0.07 - e.brow_raise * 0.04
        inner_dy = e.brow_tilt * 0.03   # tilt moves the inner end (nearest the nose)
        inner = (cx - side * 0.05, y + inner_dy)
        outer = (cx + side * 0.05, y - inner_dy)
        self._round_line(d, inner, outer, 0.028, self.palette.eyes)

    def _mouth(self, d, e: Expression) -> None:
        cx, cy, half = 0.5, 0.68, 0.07
        bend = e.mouth_curve * 0.045  # >0: the middle drops below the ends = smile
        steps = 16
        top = []
        for i in range(steps + 1):
            t = i / steps * 2 - 1                         # -1 .. 1 across the mouth
            top.append((cx + t * half, cy - bend / 2 + bend * (1 - t * t)))  # a parabola
        if e.mouth_open > 0.05:
            gap = e.mouth_open * 0.09
            bottom = [(x, y + gap * (1 - ((x - cx) / half) ** 2)) for x, y in reversed(top)]
            shape = [(self._x(x), self._y(y)) for x, y in top + bottom]
            d.polygon(shape, fill=self.palette.mouth_inside, outline=self.palette.mouth,
                      width=round(self._px(0.015)))
        else:
            points = [(self._x(x), self._y(y)) for x, y in top]
            d.line(points, fill=self.palette.mouth, width=round(self._px(0.022)), joint="curve")
            for x, y in (points[0], points[-1]):  # rounded ends
                r = self._px(0.011)
                d.ellipse((x - r, y - r, x + r, y + r), fill=self.palette.mouth)

    def _blush(self, big: Image.Image, e: Expression) -> Image.Image:
        """See-through pink cheeks: drawn on a transparent layer, then laid on top."""
        layer = Image.new("RGBA", big.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        # Square root: even a little blush is visible on the dark background
        alpha = round(230 * min(1.0, e.blush) ** 0.5)
        for side in (-1, 1):
            cx, cy = 0.5 + side * 0.24, 0.6
            d.ellipse((self._x(cx - 0.06), self._y(cy - 0.03), self._x(cx + 0.06),
                       self._y(cy + 0.03)), fill=(*self.palette.blush, alpha))
        return Image.alpha_composite(big.convert("RGBA"), layer).convert("RGB")

    def _extra(self, d, extra: str) -> None:
        if extra == "heart":
            self._heart(d, 0.81, 0.24, 0.05)
        elif extra == "zzz":
            # Rising between the brows, kept well inside the round edge
            for x, y, s in ((0.50, 0.25, 0.06), (0.57, 0.18, 0.075), (0.66, 0.12, 0.09)):
                d.text((self._x(x), self._y(y)), "z", fill=self.palette.eyes,
                       font_size=round(self._px(s)), anchor="mm")
        elif extra == "dots":
            for i in range(3):
                x, y, r = 0.58 + i * 0.065, 0.19 - i * 0.02, 0.013 + i * 0.005
                d.ellipse((self._x(x - r), self._y(y - r), self._x(x + r), self._y(y + r)),
                          fill=self.palette.eyes)

    def _heart(self, d, cx: float, cy: float, size: float) -> None:
        points = []
        for i in range(48):  # the classic heart curve
            t = i / 48 * 2 * math.pi
            x = 16 * math.sin(t) ** 3
            y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
            points.append((self._x(cx + x / 17 * size), self._y(cy - y / 17 * size)))
        d.polygon(points, fill=self.palette.heart)
