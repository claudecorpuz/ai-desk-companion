from typing import Protocol


class Servos(Protocol):
    """Anything that can drive July's head servos: the PiicoDev Servo Driver, a PC preview,
    a test fake.

    Speaks in pulse widths (microseconds), the language every hobby servo understands:
    about 500 us = one end, 1500 us = middle, 2500 us = the other end, sent 50 times a
    second. Turning degrees into pulses (and limits, centre, smoothing) is the Head's job,
    so a different servo board only needs a new driver.
    """

    channels: int  # how many servos the board can drive

    def set_pulse(self, channel: int, pulse_us: float) -> None:
        """Hold the servo on this channel (numbered as printed on the board) at this pulse width."""
        ...

    def relax(self, channel: int) -> None:
        """Stop sending pulses: the servo goes limp and quiet (no hum, no jitter, no heat)."""
        ...

    def close(self) -> None:
        """Relax every servo and let go of the hardware."""
        ...


class MemoryServos:
    """Remembers what it was told instead of moving anything: for tests."""

    def __init__(self, channels: int = 4):
        self.channels = channels
        self.pulses: dict[int, float | None] = {}  # channel -> last pulse; None = relaxed
        self.history: list[tuple[int, float | None]] = []
        self.closed = False

    def _check(self, channel: int) -> None:
        if not 1 <= channel <= self.channels:
            raise ValueError(f"channel {channel} isn't 1..{self.channels}")

    def set_pulse(self, channel: int, pulse_us: float) -> None:
        self._check(channel)
        self.pulses[channel] = pulse_us
        self.history.append((channel, pulse_us))

    def relax(self, channel: int) -> None:
        self._check(channel)
        self.pulses[channel] = None
        self.history.append((channel, None))

    def close(self) -> None:
        for channel in range(1, self.channels + 1):
            self.pulses[channel] = None
        self.closed = True
