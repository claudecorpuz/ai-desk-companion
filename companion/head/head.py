"""July's head: smooth, safe movement on top of any Servos driver.

Like the face's Animator: the rest of July only *asks* (look, center); those calls return at
once, and one asyncio task moves the servos on its own schedule. update(now) does one step,
so tests can drive it with a fake clock.

Servos are only sent pulses while something moves. After `relax_after_s` without moving they
are relaxed (no pulses), which stops the hum and jitter that cheap servos make while holding,
and keeps them cool. The next move simply starts sending pulses again.
"""
import asyncio
import time
from collections.abc import Callable

from companion.config import HeadConfig
from companion.head.motion import Axis
from companion.head.servo_math import angle_to_pulse_us
from companion.head.servos import Servos


class Head:
    def __init__(self, servos: Servos, config: HeadConfig,
                 clock: Callable[[], float] = time.monotonic,
                 report: Callable[[str], None] = print):
        self.servos, self.config, self.clock, self.report = servos, config, clock, report
        now = clock()
        self.pan = Axis(config.pan, config.speed_dps, now)
        self.tilt = Axis(config.tilt, config.speed_dps, now)
        self._sent: dict[int, float] = {}  # channel -> last pulse sent (missing = relaxed)
        self._still_since: float | None = None
        self._dirty = True                 # send the starting position on the first update
        self._was_moving = False           # so the exact end of a move is sent once it finishes
        self._running = False

    # --- what the rest of July can ask for (all return at once) -------------------
    def look(self, pan: float | None = None, tilt: float | None = None,
             speed_dps: float | None = None) -> None:
        """Turn to `pan`, `tilt` degrees from centre (None = leave that axis where it is).
        Values past the safe limits are held at the limit."""
        now = self.clock()
        if pan is not None:
            self.pan.go(pan, now, speed_dps)
        if tilt is not None:
            self.tilt.go(tilt, now, speed_dps)
        self._dirty = True

    def center(self, speed_dps: float | None = None) -> None:
        self.look(0, 0, speed_dps)

    @property
    def position(self) -> tuple[float, float]:
        now = self.clock()
        return self.pan.at(now), self.tilt.at(now)

    # --- one step -------------------------------------------------------------------
    def update(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        moving = self.pan.moving(now) or self.tilt.moving(now)
        # A tick rarely lands exactly on a move's last moment, so the tick right after a move
        # ends sends the final position too; otherwise the servo can stop a pulse short.
        just_stopped, self._was_moving = self._was_moving and not moving, moving
        if moving or self._dirty or just_stopped:
            self._dirty = False
            self._still_since = None
            for axis in (self.pan, self.tilt):
                self._send(axis, axis.at(now))
            if not moving:
                self._still_since = now
            return
        if self._still_since is None:
            self._still_since = now
        relax_after = self.config.relax_after_s
        if relax_after > 0 and self._sent and now - self._still_since >= relax_after:
            for channel in list(self._sent):
                self.servos.relax(channel)
            self._sent.clear()

    def _send(self, axis: Axis, position: float) -> None:
        c = axis.config
        pulse = round(angle_to_pulse_us(axis.servo_deg(position), c.min_us, c.max_us, c.range_deg))
        if self._sent.get(c.channel) != pulse:  # 1 us steps: don't repeat an identical pulse
            self.servos.set_pulse(c.channel, pulse)
            self._sent[c.channel] = pulse

    # --- the loop -------------------------------------------------------------------
    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        period = 1 / self.config.update_hz
        next_tick = loop.time()
        self._running = True
        while self._running:
            try:
                # An I2C write takes well under a millisecond: no need for a worker thread
                self.update()
            except Exception as error:
                # A broken servo board must never stop July talking: say so once, stop moving
                self.report(f"[head] servo update failed, head stopped: {error}")
                break
            next_tick += period
            delay = next_tick - loop.time()
            if delay < 0:
                next_tick = loop.time()
            await asyncio.sleep(max(0.0, delay))

    def stop(self) -> None:
        self._running = False
