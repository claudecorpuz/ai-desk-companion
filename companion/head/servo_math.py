"""The two small sums that turn "point the head at 120 degrees" into numbers the chip understands.

YOUR EXERCISE (Phase 4 step 2): replace each `raise NotImplementedError` with the real code,
then run `python -m pytest tests/test_head.py -k math` until those tests pass.

1. angle_to_pulse_us: a servo turns 0..range_deg degrees as its pulse goes min_us..max_us.
   It's a straight line, like mapping a percentage onto a progress bar:
       0 degrees          -> min_us
       range_deg degrees  -> max_us
       halfway            -> halfway between them
   Angles outside 0..range_deg must be clamped (held at the nearest end) first: a servo told to
   go past its end strains against its gears. Hint: Python has min() and max(), as in C#.

2. pulse_us_to_counts: the PCA9685 chip doesn't take microseconds. It splits each PWM period
   into 4096 steps ("counts") and you tell it after how many counts to switch the pulse off.
   At pwm_hz = 50 one period is 1_000_000 / 50 = 20_000 us, so 1 count = 20_000 / 4096 us.
   Work out how many counts make pulse_us, round to the nearest whole count, and keep it
   within 0..4095. Hint: round() and int() work as in C# (Math.Round, (int)).
"""

COUNTS = 4096  # the PCA9685 splits every PWM period into this many steps (12 bits)


def angle_to_pulse_us(angle_deg: float, min_us: float, max_us: float,
                      range_deg: float = 180) -> float:
    """Degrees -> pulse width in microseconds, clamped to 0..range_deg."""
    raise NotImplementedError("Your exercise: see the note at the top of this file")


def pulse_us_to_counts(pulse_us: float, pwm_hz: float) -> int:
    """Pulse width in microseconds -> PCA9685 counts (0..4095) at this PWM frequency."""
    raise NotImplementedError("Your exercise: see the note at the top of this file")
