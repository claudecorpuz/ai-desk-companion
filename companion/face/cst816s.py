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
from companion.face.touch import (Gesture, LongPressTimer, OnTouch, RepeatFilter, TouchEvent,
                                  unrotate)

# Registers (addresses inside the chip), from the CST816S register sheet
GESTURE = 0x01      # 6 bytes from here: gesture, finger count, X high, X low, Y high, Y low
CHIP_ID = 0xA7
READ_TRIES = 3          # the chip sometimes doesn't answer the first read (Errno 121)
RETRY_DELAY_S = 0.003
REPORT_EVERY_S = 10.0   # say so at most this often
MOTION_MASK = 0xEC  # bit 0 = report double taps (off after every reset)
IRQ_CTL = 0xFA      # what rings the TP_INT doorbell

# What rings the doorbell, as in Waveshare's demo:
# gesture mode: only recognised gestures (bit 4, EnMotion; bit 0, OnceWLP = long press
#   once, which the CST816T ignores)
# mixed mode: also while a finger is down (bit 6, EnTouch, every ~10 ms) and when it
#   lands or lifts (bit 5, EnChange), so we can time long presses ourselves
IRQ_ON_GESTURE = 0x11
IRQ_ON_TOUCH_AND_GESTURE = 0x71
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


LIFTED = 1  # the 'event' in the top 2 bits of the X-high byte: 0 down, 1 lifted, 2 contact


def finger_down(data: bytes | list[int]) -> bool:
    """Is a finger on the screen in this report? Finger count > 0, and not a 'lifted' report."""
    return data[1] > 0 and (data[2] >> 6) != LIFTED


def position(data: bytes | list[int]) -> tuple[int, int]:
    return ((data[2] & 0x0F) << 8) | data[3], ((data[4] & 0x0F) << 8) | data[5]


def decode(data: bytes | list[int]) -> TouchEvent | None:
    """The 6 bytes read from register 0x01 -> a TouchEvent (None = no gesture we know).

    X and Y are 12-bit numbers split over two bytes: the low 4 bits of the 'high'
    byte, then a whole 'low' byte. In C#: ((hi & 0x0F) << 8) | lo.
    """
    gesture = GESTURES.get(data[0])
    if gesture is None:
        return None
    return TouchEvent(gesture, *position(data))


class ReportReader:
    """Turns the chip's reports into gestures (panel coordinates). No hardware in here,
    so tests can feed it bytes.

    long_press_s > 0: we time long presses ourselves and ignore the chip's late one.
    long_press_s = 0: the chip decides everything (gesture mode).
    """

    def __init__(self, long_press_s: float):
        self._repeats = RepeatFilter()
        self._long_press = LongPressTimer(long_press_s) if long_press_s > 0 else None

    def read(self, data: bytes | list[int], now: float) -> list[TouchEvent]:
        events = []
        if self._long_press is not None:
            x, y = position(data)
            held = self._long_press.update(finger_down(data), x, y, now)
            if held:
                events.append(held)
        event = decode(data)
        if event is None:
            return events
        if self._long_press is not None and event.gesture is Gesture.LONG_PRESS:
            return events  # the chip's own long press, ~2 s late: we've done ours
        if self._repeats.fresh(event.gesture, now):
            events.append(event)
        return events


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
        self._reader = ReportReader(config.long_press_s)
        self._irq_mode = IRQ_ON_TOUCH_AND_GESTURE if config.long_press_s > 0 else IRQ_ON_GESTURE
        self.on_raw: Callable[[list[int]], None] | None = None  # see every report (touch --raw)
        self._failed_reads = 0
        self._last_failure_report = float("-inf")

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
        self._bus.write_byte_data(self.address, IRQ_CTL, self._irq_mode)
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
        data = self._read_report()
        if data is None:
            return
        if self.on_raw:
            self.on_raw(data)
        for event in self._reader.read(data, time.monotonic()):
            if self._on_touch is None:
                return
            self._on_touch(unrotate(event, self.rotation, self.width, self.height))

    def _read_report(self) -> list[int] | None:
        """Read the 6 report bytes. The CST816T sometimes doesn't answer (Errno 121) right after
        it rings the doorbell, while it's still busy, so try again a few ms later. Only report
        when every try fails, and at most once per REPORT_EVERY_S, so the screen isn't flooded."""
        for attempt in range(READ_TRIES):
            try:
                return self._bus.read_i2c_block_data(self.address, GESTURE, 6)
            except OSError as error:  # a missed read shouldn't kill the whole app
                last = error
                time.sleep(RETRY_DELAY_S)
        self._failed_reads += 1
        now = time.monotonic()
        if now - self._last_failure_report >= REPORT_EVERY_S:
            self.report(f"[touch] couldn't read the chip after {READ_TRIES} tries "
                        f"({self._failed_reads} missed so far): {last}")
            self._last_failure_report = now
        return None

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
