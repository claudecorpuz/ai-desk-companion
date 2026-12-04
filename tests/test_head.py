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
    servos.set_pulse(2, 1500)  # channel 2 = chip output 1, registers from 0x0A
    assert bus.writes[-1] == (0x44, LED0_ON_L + 4, [0, 0, 307 & 0xFF, 307 >> 8])


def test_relax_sets_full_off():
    bus = FakeBus()
    servos = PCA9685Servos(HeadConfig(), bus=bus)
    servos.relax(1)
    assert bus.writes[-1] == (0x44, LED0_ON_L, [0, 0, 0, FULL_OFF])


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
