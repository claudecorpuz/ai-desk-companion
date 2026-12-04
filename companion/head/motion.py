"""Where one axis of the head is at any moment: pure maths, no hardware, no asyncio.

Positions are degrees from the axis's centre, the way the rest of July thinks:
  pan  +  = July turns to his right,  -  = his left
  tilt +  = he looks up,               -  = down
Only `servo_deg` knows about the servo's own 0..180 scale, its centre and which way it turns.
"""
from companion.config import ServoConfig
from companion.face.animator import smoothstep

MIN_MOVE_S = 0.15  # even a tiny move takes this long, so it never looks like a twitch


class Axis:
    def __init__(self, config: ServoConfig, speed_dps: float, now: float):
        self.config = config
        self.speed_dps = speed_dps
        self.low = config.min_deg - config.center_deg   # e.g. 45 - 90 = -45
        self.high = config.max_deg - config.center_deg  # e.g. 135 - 90 = +45
        self._from = self._to = 0.0
        self._start, self._duration = now, 0.0

    def clamp(self, position: float) -> float:
        return min(max(position, self.low), self.high)

    def go(self, target: float, now: float, speed_dps: float | None = None) -> None:
        """Start moving to `target` from wherever the axis is right now (even mid-move)."""
        here = self.at(now)
        target = self.clamp(target)
        speed = speed_dps or self.speed_dps
        self._from, self._to, self._start = here, target, now
        # smoothstep's top speed is 1.5x its average, so allow 1.5x the time
        self._duration = max(MIN_MOVE_S, 1.5 * abs(target - here) / speed) if target != here else 0.0

    def at(self, now: float) -> float:
        """Position at time `now`: eases out of the start and into the target."""
        if self._duration <= 0:
            return self._to
        progress = (now - self._start) / self._duration
        if progress >= 1:
            return self._to
        return self._from + (self._to - self._from) * smoothstep(progress)

    def moving(self, now: float) -> bool:
        return self._duration > 0 and now < self._start + self._duration

    @property
    def target(self) -> float:
        return self._to

    def servo_deg(self, position: float) -> float:
        """From July's degrees-from-centre to the servo's own scale."""
        return self.config.center_deg + (-position if self.config.invert else position)
