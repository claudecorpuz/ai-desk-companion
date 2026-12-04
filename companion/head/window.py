"""PC preview of the head: a window that draws where each servo points, so the head code can be
written and tried without the Pi or the servo board.

Reuses the face's preview window (companion/face/window.py), which already runs Tk on its own
thread; this class only draws a picture and hands it over.
"""
from PIL import Image, ImageDraw

from companion.config import DisplayConfig, HeadConfig
from companion.face.window import WindowDisplay

SIZE = 240
STANDARD = (500.0, 2500.0, 180.0)  # pulse -> angle for drawing only: 500..2500 us = 0..180 degrees


def pulse_to_angle(pulse_us: float) -> float:
    low, high, span = STANDARD
    return (pulse_us - low) / (high - low) * span


class WindowServos:
    channels = 4

    def __init__(self, config: HeadConfig, window: WindowDisplay | None = None):
        self._names = {config.pan.channel: "pan", config.tilt.channel: "tilt"}
        self.pulses: dict[int, float | None] = {}
        self._last: dict[int, float] = {}  # where each servo was last sent, kept while relaxed
        self._window = window or WindowDisplay(
            DisplayConfig(driver="window", width=SIZE, height=SIZE, shape="rect", window_scale=1),
            title="July's head (preview)",
            position=(40 + 2 * 240 + 60, 40))  # to the right of the face window (240 px x2)
        self._draw()

    def set_pulse(self, channel: int, pulse_us: float) -> None:
        self.pulses[channel] = pulse_us
        self._last[channel] = pulse_us
        self._draw()

    def relax(self, channel: int) -> None:
        self.pulses[channel] = None
        self._draw()

    def close(self) -> None:
        self._window.close()

    def _draw(self) -> None:
        """Looking at July from the front: the dot moves left/right with pan, up/down with tilt.
        90 degrees on both = dead centre. Grey = relaxed (no pulse)."""
        img = Image.new("RGB", (SIZE, SIZE), (24, 24, 28))
        d = ImageDraw.Draw(img)
        c = SIZE // 2
        d.line((20, c, SIZE - 20, c), fill=(60, 60, 70))
        d.line((c, 20, c, SIZE - 40), fill=(60, 60, 70))
        names = {name: channel for channel, name in self._names.items()}
        pan, tilt = self.pulses.get(names["pan"]), self.pulses.get(names["tilt"])
        last_pan, last_tilt = self._last.get(names["pan"]), self._last.get(names["tilt"])
        # Higher pan angle = dot further left, higher tilt = further up. Which way the real
        # servos turn is found in step 3 (calibration), not here.
        x = c - (pulse_to_angle(last_pan) - 90) / 90 * (c - 30) if last_pan else c
        y = c - (pulse_to_angle(last_tilt) - 90) / 90 * (c - 50) if last_tilt else c
        colour = (90, 210, 230) if pan and tilt else (110, 110, 110)  # grey = relaxed
        d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=colour)

        def label(pulse: float | None) -> str:
            return "relaxed" if pulse is None else f"{pulse_to_angle(pulse):5.1f} deg  {pulse:4.0f} us"

        d.text((10, SIZE - 32), f"pan  {label(pan)}", fill="white")
        d.text((10, SIZE - 16), f"tilt {label(tilt)}", fill="white")
        self._window.show(img)
