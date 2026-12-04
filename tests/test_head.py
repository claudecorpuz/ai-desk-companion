import asyncio

import pytest
from pydantic import ValidationError

from companion.config import HeadConfig, ServoConfig
from companion.head.factory import make_servos, pick_driver
from companion.head.pca9685 import (ALL_LED_OFF_H, FULL_OFF, LED0_ON_L, MODE1, PRESCALE,
                                    PCA9685Servos, prescale_for)
from companion.head.servo_math import angle_to_pulse_us, pulse_us_to_counts
from companion.head.servos import MemoryServos


# --- your exercise: companion/head/servo_math.py (run with -k math) ---

@pytest.mark.parametrize("angle, pulse", [(0, 500), (90, 1500), (180, 2500), (45, 1000)])
def test_math_angle_to_pulse_is_a_straight_line(angle, pulse):
    assert angle_to_pulse_us(angle, 500, 2500) == pytest.approx(pulse)


def test_math_angle_to_pulse_uses_the_servos_own_range():
    # a 270-degree servo: half way is 135 degrees
    assert angle_to_pulse_us(135, 500, 2500, range_deg=270) == pytest.approx(1500)
    # a calibrated servo that only needs 600..2400 us
    assert angle_to_pulse_us(90, 600, 2400) == pytest.approx(1500)


@pytest.mark.parametrize("angle, pulse", [(-30, 500), (200, 2500)])
def test_math_angle_to_pulse_clamps_angles_past_the_ends(angle, pulse):
    assert angle_to_pulse_us(angle, 500, 2500) == pytest.approx(pulse)


@pytest.mark.parametrize("pulse, counts", [(1500, 307), (500, 102), (2500, 512), (0, 0)])
def test_math_pulse_to_counts_at_50_hz(pulse, counts):
    # 1500 us of a 20000 us period = 7.5 % of 4096 = 307.2 -> 307
    assert pulse_us_to_counts(pulse, 50) == counts


def test_math_pulse_to_counts_depends_on_frequency():
    # at 100 Hz the period is 10000 us, so the same pulse is twice as many counts
    assert pulse_us_to_counts(1500, 100) == 614


def test_math_pulse_to_counts_stays_within_12_bits():
    assert pulse_us_to_counts(30_000, 50) == 4095
    assert pulse_us_to_counts(-5, 50) == 0


def test_math_pulse_to_counts_is_a_whole_number():
    assert isinstance(pulse_us_to_counts(1500, 50), int)


# --- the PCA9685 driver, against a pretend I2C bus ---

class FakeBus:
    def __init__(self):
        self.writes: list[tuple[int, int, object]] = []

    def write_byte_data(self, address, register, value):
        self.writes.append((address, register, value))

    def write_i2c_block_data(self, address, register, data):
        self.writes.append((address, register, list(data)))

    def read_byte_data(self, address, register):
        return 0x11


def test_prescale_for_50_hz_matches_the_datasheet():
    assert prescale_for(50) == 121


def test_setup_relaxes_everything_then_sets_50_hz():
    bus = FakeBus()
    PCA9685Servos(HeadConfig(), bus=bus)
    assert bus.writes[0] == (0x44, ALL_LED_OFF_H, FULL_OFF)
    assert (0x44, PRESCALE, 121) in bus.writes
    assert bus.writes[-1][1] == MODE1


def test_set_pulse_writes_on_0_and_off_after_the_counts():
    bus = FakeBus()
    servos = PCA9685Servos(HeadConfig(), bus=bus)
    servos.set_pulse(2, 1500)  # board channel 2 = chip output 2 (measured on the Pi)
    assert bus.writes[-1] == (0x44, LED0_ON_L + 4 * 2, [0, 0, 307 & 0xFF, 307 >> 8])


def test_relax_sets_full_off():
    bus = FakeBus()
    servos = PCA9685Servos(HeadConfig(), bus=bus)
    servos.relax(1)  # board channel 1 = chip output 3
    assert bus.writes[-1] == (0x44, LED0_ON_L + 4 * 3, [0, 0, 0, FULL_OFF])


def test_board_channels_are_the_chip_outputs_in_reverse():
    from companion.head.pca9685 import CHIP_OUTPUT
    assert CHIP_OUTPUT == {1: 3, 2: 2, 3: 1, 4: 0}


def test_unknown_channel_is_refused():
    servos = PCA9685Servos(HeadConfig(), bus=FakeBus())
    with pytest.raises(ValueError):
        servos.set_pulse(5, 1500)


# --- config and factory ---

def test_pan_and_tilt_need_different_channels():
    with pytest.raises(ValidationError):
        HeadConfig(pan=ServoConfig(channel=1), tilt=ServoConfig(channel=1))


def test_driver_choice():
    assert pick_driver(HeadConfig(driver="memory")) == "memory"
    assert make_servos(HeadConfig(driver="none")) is None
    assert isinstance(make_servos(HeadConfig(driver="memory")), MemoryServos)


def test_memory_servos_remember_and_relax():
    servos = MemoryServos()
    servos.set_pulse(1, 1500)
    servos.relax(1)
    assert servos.history == [(1, 1500), (1, None)]
    servos.close()
    assert servos.closed and all(p is None for p in servos.pulses.values())


# --- motion: one axis, pure maths ---

from companion.head.head import Head  # noqa: E402
from companion.head.motion import MIN_MOVE_S, Axis  # noqa: E402


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_axis_eases_from_start_to_target():
    axis = Axis(ServoConfig(channel=1), speed_dps=90, now=0)
    axis.go(30, now=0)            # 30 degrees at 90 deg/s, x1.5 for easing = 0.5 s
    assert axis.at(0) == 0
    assert 0 < axis.at(0.05) < 30 * 0.1      # slow start (smoothstep)
    assert axis.at(0.25) == pytest.approx(15)  # half way in time = half way in distance
    assert axis.at(0.5) == 30 and not axis.moving(0.5)


def test_axis_holds_targets_at_the_safe_limits():
    axis = Axis(ServoConfig(channel=1, min_deg=60, max_deg=150), speed_dps=90, now=0)
    axis.go(-90, now=0)
    assert axis.target == -30     # 60 - 90
    axis.go(90, now=10)
    assert axis.target == 60      # 150 - 90


def test_axis_changes_course_from_where_it_is():
    axis = Axis(ServoConfig(channel=1), speed_dps=90, now=0)
    axis.go(40, now=0)
    mid = axis.at(0.3)
    axis.go(-10, now=0.3)
    assert axis.at(0.3) == pytest.approx(mid)  # no jump when the target changes


def test_tiny_moves_still_take_a_moment():
    axis = Axis(ServoConfig(channel=1), speed_dps=90, now=0)
    axis.go(0.5, now=0)
    assert axis.moving(MIN_MOVE_S * 0.9)


def test_servo_deg_applies_centre_and_invert():
    assert Axis(ServoConfig(channel=1, center_deg=100), 90, 0).servo_deg(20) == 120
    assert Axis(ServoConfig(channel=1, invert=True), 90, 0).servo_deg(20) == 70


def test_limits_must_surround_the_centre():
    with pytest.raises(ValidationError):
        ServoConfig(channel=1, min_deg=100, center_deg=90)


# --- Head: the loop that sends pulses ---

def make_head(**head):
    clock = FakeClock()
    servos = MemoryServos()
    return Head(servos, HeadConfig(driver="memory", **head), clock=clock), servos, clock


def run_for(head, clock, seconds, step=0.02):
    for _ in range(round(seconds / step)):
        clock.now += step
        head.update()


def test_first_update_sends_the_centre():
    head, servos, clock = make_head()
    head.update()
    assert servos.pulses == {1: 1500, 2: 1500}


def test_look_moves_smoothly_then_stops_sending():
    head, servos, clock = make_head(relax_after_s=0)
    head.update()
    head.look(pan=45)
    run_for(head, clock, 1.0)
    pan_pulses = [p for ch, p in servos.history if ch == 1]
    assert pan_pulses[-1] == 2000                    # 135 servo degrees
    assert len(pan_pulses) > 10                      # many small steps, not one jump
    assert pan_pulses == sorted(pan_pulses)          # always the same direction
    sent = len(servos.history)
    run_for(head, clock, 1.0)
    assert len(servos.history) == sent              # still: nothing more sent


def test_servos_relax_when_still_and_wake_on_the_next_look():
    head, servos, clock = make_head(relax_after_s=2)
    head.update()
    run_for(head, clock, 2.1)
    assert servos.pulses == {1: None, 2: None}
    head.look(tilt=10)
    run_for(head, clock, 0.5)
    assert servos.pulses[2] is not None and servos.pulses[1] == 1500


def test_head_reports_and_stops_when_the_board_fails():
    class Broken(MemoryServos):
        def set_pulse(self, channel, pulse_us):
            raise OSError("I2C error")

    said = []
    head = Head(Broken(), HeadConfig(driver="memory"), report=said.append)
    asyncio.run(head.run())  # returns instead of crashing
    assert said and "head stopped" in said[0]


def test_the_exact_end_of_a_move_is_sent_even_if_no_tick_lands_on_it():
    from companion.head.head import Head
    from companion.head.servos import MemoryServos
    servos = MemoryServos()
    config = HeadConfig()
    head = Head(servos, config, clock=lambda: 0.0)
    head.update(0.0)
    head.look(20, 0, speed_dps=90)            # a move of ~0.33 s
    head.update(0.1)
    head.update(0.3)                          # last tick while moving, just short of the end
    head.update(1.0)                          # first tick after the end
    pan = config.pan.channel
    assert servos.pulses[pan] == round(1500 + 20 / 180 * 2000 * (-1 if config.pan.invert else 1))
