"""Driver for the PiicoDev Servo Driver (4 channel), which is an NXP PCA9685 chip on I2C.

How the chip works:
- It makes 16 PWM signals by itself; we only write registers over I2C when something changes.
  So the Pi does no timing at all, and the servos stay steady while Python is busy.
- PRESCALE sets the frequency: servos want 50 Hz (a pulse every 20 ms).
- Each output has 4 registers: ON (low, high) and OFF (low, high), in counts 0..4095 of the
  20 ms period. We switch on at count 0 and off after `counts`, so the pulse is counts long.
- Bit 4 of the OFF-high register = "full off": no pulse at all, the servo relaxes.

PiicoDev's channels 1..4 (printed on the board) are the chip's outputs in REVERSE: channel 1 is
output 3, channel 4 is output 0. Found on the Pi on 4 Dec 2026 with `python -m companion.head find`
(pan on channel 1 moved with output 3, tilt on channel 2 with output 2).
"""
from companion.config import HeadConfig
from companion.head.servo_math import pulse_us_to_counts

# Registers, from the PCA9685 datasheet
MODE1 = 0x00
MODE2 = 0x01
LED0_ON_L = 0x06    # output n's 4 registers start at 0x06 + 4n
ALL_LED_OFF_H = 0xFD
PRESCALE = 0xFE

# MODE1 bits
RESTART = 0x80
AUTO_INCREMENT = 0x20  # writing several bytes fills consecutive registers
SLEEP = 0x10           # oscillator off; PRESCALE can only be changed while asleep
# MODE2 bits
TOTEM_POLE = 0x04      # outputs drive high and low (what servo signal lines want)

FULL_OFF = 0x10        # bit 4 of an OFF-high register
OSCILLATOR_HZ = 25_000_000  # the chip's internal clock

CHANNELS = 4
CHIP_OUTPUT = {1: 3, 2: 2, 3: 1, 4: 0}  # PiicoDev channel -> PCA9685 output (measured, see above)


def prescale_for(pwm_hz: float, oscillator_hz: float = OSCILLATOR_HZ) -> int:
    """The datasheet's formula: round(osc / (4096 * freq)) - 1. 50 Hz -> 121."""
    return round(oscillator_hz / (4096 * pwm_hz)) - 1


class PCA9685Servos:
    channels = CHANNELS

    def __init__(self, config: HeadConfig, bus=None):
        """`bus` is for tests: anything with smbus2's read_byte_data / write_byte_data /
        write_i2c_block_data. Normally we open /dev/i2c-<head.i2c_bus> ourselves."""
        if bus is None:
            from smbus2 import SMBus

            bus = SMBus(config.i2c_bus)
        self._bus = bus
        self._address = config.address
        self._pwm_hz = config.pwm_hz
        self._setup()

    def _write(self, register: int, value: int) -> None:
        self._bus.write_byte_data(self._address, register, value)

    def _setup(self) -> None:
        import time

        self._write(ALL_LED_OFF_H, FULL_OFF)          # start with every servo relaxed
        self._write(MODE2, TOTEM_POLE)
        self._write(MODE1, SLEEP | AUTO_INCREMENT)    # sleep, so PRESCALE can be set
        self._write(PRESCALE, prescale_for(self._pwm_hz))
        self._write(MODE1, AUTO_INCREMENT)            # wake up
        time.sleep(0.001)                             # the oscillator needs 500 us to start
        self._write(MODE1, RESTART | AUTO_INCREMENT)

    def _output(self, channel: int) -> int:
        if channel not in CHIP_OUTPUT:
            raise ValueError(f"channel {channel} isn't 1..{CHANNELS}")
        return CHIP_OUTPUT[channel]

    def set_pulse(self, channel: int, pulse_us: float) -> None:
        register = LED0_ON_L + 4 * self._output(channel)
        counts = pulse_us_to_counts(pulse_us, self._pwm_hz)
        # ON at count 0, OFF after `counts`: low byte first, as the chip expects
        self._bus.write_i2c_block_data(self._address, register, [0, 0, counts & 0xFF, counts >> 8])

    def relax(self, channel: int) -> None:
        register = LED0_ON_L + 4 * self._output(channel)
        self._bus.write_i2c_block_data(self._address, register, [0, 0, 0, FULL_OFF])

    def close(self) -> None:
        try:
            self._write(ALL_LED_OFF_H, FULL_OFF)
        finally:
            close = getattr(self._bus, "close", None)
            if close:
                close()


def probe(bus_number: int, address: int) -> int | None:
    """Read MODE1 to see whether a PCA9685 answers. Returns the value, or None if nothing does.
    Fresh from power-on it reads 0x11 (asleep, answers the 'all call' address)."""
    from smbus2 import SMBus

    try:
        with SMBus(bus_number) as bus:
            return bus.read_byte_data(address, MODE1)
    except OSError:
        return None
