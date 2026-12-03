"""Phase 3 step 1: is the round screen wired right? (throwaway hardware test)

Run on the Pi:  python -m companion.face.smoke_test
It fills the screen red, green, blue, white, then draws a test pattern and
measures how fast a full frame goes over SPI, then fades the backlight.

Pins are arguments here only because this is a one-off test. The real driver
(step 2) reads them from config.yaml.
"""
import argparse
import time

import lgpio
import numpy as np
import spidev
from PIL import Image, ImageDraw

W = H = 240

# GC9A01 start-up commands, from the panel maker's reference code (same as
# Waveshare's demo). Each entry: (command byte, its data bytes).
# Most are undocumented voltage/gamma tuning; the readable ones are marked.
INIT = [
    (0xEF, []), (0xEB, [0x14]), (0xFE, []), (0xEF, []), (0xEB, [0x14]),
    (0x84, [0x40]), (0x85, [0xFF]), (0x86, [0xFF]), (0x87, [0xFF]),
    (0x88, [0x0A]), (0x89, [0x21]), (0x8A, [0x00]), (0x8B, [0x80]),
    (0x8C, [0x01]), (0x8D, [0x01]), (0x8E, [0xFF]), (0x8F, [0xFF]),
    (0xB6, [0x00, 0x20]),
    (0x36, [0x08]),        # memory access control: row/column order + BGR colour order
    (0x3A, [0x05]),        # pixel format: 16 bits per pixel (RGB565)
    (0x90, [0x08, 0x08, 0x08, 0x08]), (0xBD, [0x06]), (0xBC, [0x00]),
    (0xFF, [0x60, 0x01, 0x04]), (0xC3, [0x13]), (0xC4, [0x13]), (0xC9, [0x22]),
    (0xBE, [0x11]), (0xE1, [0x10, 0x0E]), (0xDF, [0x21, 0x0C, 0x02]),
    (0xF0, [0x45, 0x09, 0x08, 0x08, 0x26, 0x2A]),   # gamma
    (0xF1, [0x43, 0x70, 0x72, 0x36, 0x37, 0x6F]),
    (0xF2, [0x45, 0x09, 0x08, 0x08, 0x26, 0x2A]),
    (0xF3, [0x43, 0x70, 0x72, 0x36, 0x37, 0x6F]),
    (0xED, [0x1B, 0x0B]), (0xAE, [0x77]), (0xCD, [0x63]),
    (0x70, [0x07, 0x07, 0x04, 0x0E, 0x0F, 0x09, 0x07, 0x08, 0x03]),
    (0xE8, [0x34]),
    (0x62, [0x18, 0x0D, 0x71, 0xED, 0x70, 0x70, 0x18, 0x0F, 0x71, 0xEF, 0x70, 0x70]),
    (0x63, [0x18, 0x11, 0x71, 0xF1, 0x70, 0x70, 0x18, 0x13, 0x71, 0xF3, 0x70, 0x70]),
    (0x64, [0x28, 0x29, 0xF1, 0x01, 0xF1, 0x00, 0x07]),
    (0x66, [0x3C, 0x00, 0xCD, 0x67, 0x45, 0x45, 0x10, 0x00, 0x00, 0x00]),
    (0x67, [0x00, 0x3C, 0x00, 0x00, 0x00, 0x01, 0x54, 0x10, 0x32, 0x98]),
    (0x74, [0x10, 0x85, 0x80, 0x00, 0x00, 0x4E, 0x00]),
    (0x98, [0x3E, 0x07]),
    (0x35, []),            # tearing-effect signal on
    (0x21, []),            # colour inversion on (this panel needs it)
]


def find_gpio_chip() -> int:
    """The header's GPIO chip is gpiochip0 on new Pi 5 kernels, gpiochip4 on older ones."""
    for chip in range(6):
        try:
            handle = lgpio.gpiochip_open(chip)
        except lgpio.error:
            continue
        label = lgpio.gpio_get_chip_info(handle)[3]
        lgpio.gpiochip_close(handle)
        if label.startswith("pinctrl-"):  # pinctrl-rp1 (Pi 5), pinctrl-bcm2711 (Pi 4)
            return chip
    raise RuntimeError("No GPIO header chip found")


class Screen:
    def __init__(self, dc: int, rst: int, bl: int, speed_hz: int):
        self.dc, self.rst, self.bl = dc, rst, bl
        self.gpio = lgpio.gpiochip_open(find_gpio_chip())
        for pin in (dc, rst, bl):
            lgpio.gpio_claim_output(self.gpio, pin, 0)
        self.spi = spidev.SpiDev()
        self.spi.open(0, 0)        # SPI bus 0, chip select 0 (GPIO8): the kernel drives CS
        self.spi.mode = 0
        self.spi.max_speed_hz = speed_hz

    def command(self, cmd: int, data: list[int] | bytes = ()) -> None:
        lgpio.gpio_write(self.gpio, self.dc, 0)  # DC low: "this byte is a command"
        self.spi.writebytes([cmd])
        if data:
            lgpio.gpio_write(self.gpio, self.dc, 1)  # DC high: "these bytes are data"
            self.spi.writebytes2(data)  # writebytes2 splits big buffers into chunks for us

    def start(self) -> None:
        for level, wait in ((1, 0.01), (0, 0.01), (1, 0.12)):  # hardware reset pulse
            lgpio.gpio_write(self.gpio, self.rst, level)
            time.sleep(wait)
        for cmd, data in INIT:
            self.command(cmd, data)
        self.command(0x11)  # wake from sleep
        time.sleep(0.12)
        self.command(0x29)  # display on
        time.sleep(0.02)
        lgpio.gpio_write(self.gpio, self.bl, 1)  # backlight full on

    def show(self, image: Image.Image) -> None:
        self.command(0x2A, [0, 0, 0, W - 1])  # columns 0..239
        self.command(0x2B, [0, 0, 0, H - 1])  # rows 0..239
        self.command(0x2C, to_rgb565(image))  # write the pixels

    def backlight(self, percent: float) -> None:
        lgpio.tx_pwm(self.gpio, self.bl, 1000, percent)  # 1 kHz software PWM

    def close(self) -> None:
        self.spi.close()
        lgpio.gpiochip_close(self.gpio)


def to_rgb565(image: Image.Image) -> bytes:
    """24-bit RGB (8+8+8) -> 16-bit RGB565 (5+6+5), big-endian, for the whole image at once."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint16)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    pixels = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return pixels.astype(">u2").tobytes()


def test_pattern() -> Image.Image:
    img = Image.new("RGB", (W, H), "black")
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, W - 3, H - 3), outline="white", width=3)  # should touch the round edge
    d.rectangle((50, 50, 90, 90), fill="red")                   # top-left should be RED
    d.rectangle((150, 50, 190, 90), fill="lime")                # top-right GREEN
    d.rectangle((50, 150, 90, 190), fill="blue")                # bottom-left BLUE
    d.text((100, 112), "July", fill="white", font_size=24, anchor="lm") if False else \
        d.text((W // 2, H // 2), "July", fill="white", anchor="mm", font_size=28)
    return img


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dc", type=int, default=25)
    p.add_argument("--rst", type=int, default=27)
    p.add_argument("--bl", type=int, default=18)
    p.add_argument("--mhz", type=float, default=40)
    a = p.parse_args()

    screen = Screen(a.dc, a.rst, a.bl, int(a.mhz * 1_000_000))
    try:
        screen.start()
        for name in ("red", "lime", "blue", "white"):
            print(f"Filling {name}...")
            screen.show(Image.new("RGB", (W, H), name))
            time.sleep(1)

        print("Test pattern: white ring at the edge, RED top-left, GREEN top-right, BLUE bottom-left, 'July' in the middle")
        frame = test_pattern()
        start = time.perf_counter()
        for _ in range(20):
            screen.show(frame)
        each = (time.perf_counter() - start) / 20
        print(f"One full frame: {each * 1000:.1f} ms at {a.mhz:g} MHz (max ~{1 / each:.0f} frames/s)")

        time.sleep(2)
        print("Backlight fade 100% -> 10% -> 100%")
        for percent in list(range(100, 9, -5)) + list(range(10, 101, 5)):
            screen.backlight(percent)
            time.sleep(0.05)
        print("Done. The pattern stays on screen; Ctrl+C is not needed.")
    finally:
        screen.close()


if __name__ == "__main__":
    main()
