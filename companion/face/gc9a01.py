"""Driver for the Waveshare 1.28" round LCD (GC9A01 chip) on a Raspberry Pi.

SPI carries the bytes; three GPIO pins do the rest: DC says "command or data",
RST resets the chip, BL dims the backlight.
"""
import time

import numpy as np
from PIL import Image

from companion.config import DisplayConfig

# Start-up commands, from the panel maker's reference code (same as Waveshare's
# demo). Each entry: (command byte, its data bytes). Most are undocumented
# voltage and gamma tuning; the readable ones are marked.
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
SLEEP_OUT, DISPLAY_ON, DISPLAY_OFF = 0x11, 0x29, 0x28
COLUMNS, ROWS, WRITE_PIXELS = 0x2A, 0x2B, 0x2C
PWM_HZ = 1000

ROTATE = {0: None, 90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
          270: Image.Transpose.ROTATE_90}  # Pillow turns anticlockwise; config means clockwise


def to_rgb565(image: Image.Image) -> bytes:
    """24-bit RGB (8+8+8 bits) -> 16-bit RGB565 (5+6+5), big-endian, all pixels at once.

    Green gets the extra bit because our eyes are most sensitive to green.
    """
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint16)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    pixels = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return pixels.astype(">u2").tobytes()  # ">u2" = big-endian 16-bit, the order the chip wants


def find_gpio_chip(lgpio) -> int:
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


class GC9A01Display:
    def __init__(self, config: DisplayConfig):
        # Imported here, not at the top, so this file still loads on the PC (for tests)
        import lgpio
        import spidev

        self._lgpio = lgpio
        self.width, self.height, self.shape = config.width, config.height, config.shape
        self.pins = config.pins
        self._rotate = ROTATE[config.rotation]

        self._gpio = lgpio.gpiochip_open(find_gpio_chip(lgpio))
        for pin in (self.pins.dc, self.pins.rst, self.pins.bl):
            lgpio.gpio_claim_output(self._gpio, pin, 0)
        self._spi = spidev.SpiDev()
        self._spi.open(config.spi_bus, config.spi_device)  # the kernel drives chip select
        self._spi.mode = 0
        self._spi.max_speed_hz = int(config.spi_mhz * 1_000_000)

        self._start()
        self.show(Image.new("RGB", (self.width, self.height), "black"))  # clear old pixels
        self.set_brightness(config.brightness)  # light up only once the screen is clean

    def _command(self, cmd: int, data: list[int] | bytes = ()) -> None:
        self._lgpio.gpio_write(self._gpio, self.pins.dc, 0)  # DC low: "this byte is a command"
        self._spi.writebytes([cmd])
        if data:
            self._lgpio.gpio_write(self._gpio, self.pins.dc, 1)  # DC high: "these are data"
            self._spi.writebytes2(data)  # writebytes2 splits big buffers into chunks

    def _start(self) -> None:
        for level, wait in ((1, 0.01), (0, 0.01), (1, 0.12)):  # hardware reset pulse
            self._lgpio.gpio_write(self._gpio, self.pins.rst, level)
            time.sleep(wait)
        for cmd, data in INIT:
            self._command(cmd, data)
        self._command(SLEEP_OUT)
        time.sleep(0.12)  # the datasheet asks for 120 ms after waking
        self._command(DISPLAY_ON)
        time.sleep(0.02)

    def show(self, image: Image.Image) -> None:
        if image.size != (self.width, self.height):
            raise ValueError(f"Frame is {image.size}, screen is {(self.width, self.height)}")
        if self._rotate is not None:
            image = image.transpose(self._rotate)
        self._command(COLUMNS, [0, 0, (self.width - 1) >> 8, (self.width - 1) & 0xFF])
        self._command(ROWS, [0, 0, (self.height - 1) >> 8, (self.height - 1) & 0xFF])
        self._command(WRITE_PIXELS, to_rgb565(image))

    def set_brightness(self, percent: float) -> None:
        percent = max(0.0, min(100.0, percent))
        if percent in (0.0, 100.0):  # plain on/off: no PWM flicker at the ends
            self._lgpio.tx_pwm(self._gpio, self.pins.bl, 0, 0)  # stop any PWM first
            self._lgpio.gpio_write(self._gpio, self.pins.bl, int(percent > 0))
        else:
            self._lgpio.tx_pwm(self._gpio, self.pins.bl, PWM_HZ, percent)

    def close(self) -> None:
        try:
            self.set_brightness(0)
            self._command(DISPLAY_OFF)
        finally:
            self._spi.close()
            self._lgpio.gpiochip_close(self._gpio)
