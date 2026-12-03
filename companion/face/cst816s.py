"""Driver for the CST816S touch chip on the Waveshare 1.28" round LCD.

How the chip talks:
- I2C (pins 3 and 5, address 0x15) carries the data: we read its registers like
  reading fields of a struct at a fixed address.
- TP_INT is a doorbell: the chip pulls it low when it has recognised a gesture.
  We wait for that instead of asking over and over, because the chip falls asleep
  a moment after the last touch and doesn't answer I2C while asleep (that's why
  `i2cdetect` only found it while you were touching the screen). A touch wakes it.
- TP_RST resets it, which also wakes it, so we can set it up at start.
"""
import time
from collections.abc import Callable

from companion.config import TouchConfig
from companion.face.gc9a01 import find_gpio_chip
from companion.face.touch import Gesture, OnTouch, RepeatFilter, TouchEvent, unrotate

# Registers (addresses inside the chip), from the CST816S register sheet
GESTURE = 0x01      # 6 bytes from here: gesture, finger count, X high, X low, Y high, Y low
CHIP_ID = 0xA7
MOTION_MASK = 0xEC  # bit 0 = report double taps (off after every reset)
IRQ_CTL = 0xFA      # what rings the TP_INT doorbell

# Gesture mode, as in Waveshare's demo: ring the doorbell once per recognised gesture
# (bit 4, EnMotion) and only once for a long press (bit 0, OnceWLP), not every few ms.
IRQ_ON_GESTURE = 0x11
DOUBLE_TAP_ON = 0x01

# Tested 4 Dec 2026: ours is a CST816T. It ignores OnceWLP and keeps reporting a long
# press or swipe every ~12 ms while the finger is down, so RepeatFilter keeps the first.
KNOWN_CHIPS = {0xB4: "CST816S", 0xB5: "CST816T", 0xB6: "CST816D"}

# The chip's gesture codes -> our names. Direction names are the chip's; whether its
# "up" is really up on our screen gets checked on the Pi.
GESTURES = {
    0x01: Gesture.SWIPE_UP,
    0x02: Gesture.SWIPE_DOWN,
    0x03: Gesture.SWIPE_LEFT,
    0x04: Gesture.SWIPE_RIGHT,
    0x05: Gesture.TAP,
    0x0B: Gesture.DOUBLE_TAP,
    0x0C: Gesture.LONG_PRESS,
}


def decode(data: bytes | list[int]) -> TouchEvent | None:
    """The 6 bytes read from register 0x01 -> a TouchEvent (None = no gesture we know).

    X and Y are 12-bit numbers split over two bytes: the low 4 bits of the 'high'
    byte, then a whole 'low' byte. In C#: ((hi & 0x0F) << 8) | lo.
    """
    gesture = GESTURES.get(data[0])
    if gesture is None:
        return None
    x = ((data[2] & 0x0F) << 8) | data[3]
    y = ((data[4] & 0x0F) << 8) | data[5]
    return TouchEvent(gesture, x, y)


class CST816STouch:
    def __init__(self, config: TouchConfig, rotation: int = 0, width: int = 240,
                 height: int = 240, report: Callable[[str], None] = print):
        # Imported here, not at the top, so this file still loads on the PC (for tests)
        import lgpio
        from smbus2 import SMBus

        self._lgpio = lgpio
        self.address = config.address
        self.pins = config.pins
        self.rotation, self.width, self.height = rotation, width, height
        self.report = report
        self._on_touch: OnTouch | None = None
        self._callback = None
        self._repeats = RepeatFilter()

        self._bus = None
        self._gpio = lgpio.gpiochip_open(find_gpio_chip(lgpio))
        try:
            self._bus = SMBus(config.i2c_bus)
            lgpio.gpio_claim_output(self._gpio, self.pins.rst, 1)
            self.chip = self._wake_and_set_up()
        except Exception:
            self.close()
            raise

    def _wake_and_set_up(self) -> str:
        for level, wait in ((0, 0.01), (1, 0.1)):  # reset pulse; the chip needs ~100 ms after
            self._lgpio.gpio_write(self._gpio, self.pins.rst, level)
            time.sleep(wait)
        # Straight after reset the chip is awake for a moment: set it up before it dozes off
        chip_id = self._read_byte(CHIP_ID)
        self._bus.write_byte_data(self.address, MOTION_MASK, DOUBLE_TAP_ON)
        self._bus.write_byte_data(self.address, IRQ_CTL, IRQ_ON_GESTURE)
        return KNOWN_CHIPS.get(chip_id, f"unknown chip 0x{chip_id:02X}")

    def _read_byte(self, register: int, tries: int = 5) -> int:
        for attempt in range(tries):
            try:
                return self._bus.read_byte_data(self.address, register)
            except OSError:
                if attempt == tries - 1:
                    raise RuntimeError(
                        f"The touch chip doesn't answer at I2C address 0x{self.address:02X} "
                        f"even after a reset. Check TP_SDA (pin 3), TP_SCL (pin 5) and "
                        f"TP_RST (GPIO{self.pins.rst})") from None
                time.sleep(0.02)
        raise AssertionError("unreachable")

    def start(self, on_touch: OnTouch) -> None:
        self._on_touch = on_touch
        lgpio = self._lgpio
        try:  # pull-up so the line rests high; some kernels refuse bias settings
            lgpio.gpio_claim_alert(self._gpio, self.pins.interrupt, lgpio.FALLING_EDGE,
                                   lgpio.SET_PULL_UP)
        except lgpio.error:
            lgpio.gpio_claim_alert(self._gpio, self.pins.interrupt, lgpio.FALLING_EDGE)
        # lgpio runs this function on its own thread each time TP_INT falls (high -> low)
        self._callback = lgpio.callback(self._gpio, self.pins.interrupt, lgpio.FALLING_EDGE,
                                        self._doorbell)

    def _doorbell(self, chip: int, gpio: int, level: int, tick: int) -> None:
        try:
            data = self._bus.read_i2c_block_data(self.address, GESTURE, 6)
        except OSError as error:  # a missed read shouldn't kill the whole app
            self.report(f"[touch] couldn't read the chip: {error}")
            return
        event = decode(data)
        if event is None or self._on_touch is None:
            return
        if not self._repeats.fresh(event.gesture, time.monotonic()):
            return
        self._on_touch(unrotate(event, self.rotation, self.width, self.height))

    def close(self) -> None:
        self._on_touch = None
        if self._callback is not None:
            self._callback.cancel()
            self._callback = None
        try:
            if self._bus is not None:
                self._bus.close()
        finally:
            self._lgpio.gpiochip_close(self._gpio)  # also frees the pins we claimed
