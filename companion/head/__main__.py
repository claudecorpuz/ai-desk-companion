"""Try July's head servos.

  python -m companion.head info               which driver, and whether the servo board answers
  python -m companion.head center             both servos to 90 degrees and hold (fit the arms now)
  python -m companion.head move pan 120       one servo to an angle and hold
  python -m companion.head sweep              gentle 70..110 degree sweep on each axis

Uses the servo board on the Pi and a preview window on the PC (head.driver: auto);
--driver overrides it. Servos hold until you press Enter, then relax.
"""
import argparse
import time

from companion.config import HeadConfig, ServoConfig, load_config
from companion.head.factory import make_servos, pick_driver
from companion.head.servo_math import angle_to_pulse_us
from companion.head.servos import Servos


def pulse_for(axis: ServoConfig, angle_deg: float) -> float:
    return angle_to_pulse_us(angle_deg, axis.min_us, axis.max_us, axis.range_deg)


def hold(servos: Servos, config: HeadConfig) -> None:
    input("Holding. Press Enter to relax the servos... ")
    for axis in (config.pan, config.tilt):
        servos.relax(axis.channel)
    time.sleep(0.3)  # let the preview window draw 'relaxed' before closing


def info(config: HeadConfig, driver: str) -> None:
    print(f"head.driver: {config.driver} -> {driver}")
    print(f"pan on channel {config.pan.channel}, tilt on channel {config.tilt.channel}")
    if driver == "pca9685":
        from companion.head.pca9685 import probe

        mode1 = probe(config.i2c_bus, config.address)
        if mode1 is None:
            print(f"Nothing answers at 0x{config.address:02X} on I2C bus {config.i2c_bus}. "
                  f"Check the wiring and run `i2cdetect -y {config.i2c_bus}`.")
        else:
            print(f"Servo board answers at 0x{config.address:02X} (MODE1 = 0x{mode1:02X}).")


def sweep(servos: Servos, config: HeadConfig) -> None:
    for name, axis in (("pan", config.pan), ("tilt", config.tilt)):
        print(f"Sweeping {name} 70 -> 110 -> 90 degrees")
        for angle in [*range(90, 69, -2), *range(70, 111, 2), *range(110, 89, -2)]:
            servos.set_pulse(axis.channel, pulse_for(axis, angle))
            time.sleep(0.04)
    hold(servos, config)


def main() -> None:
    parser = argparse.ArgumentParser(description="Try July's head servos")
    parser.add_argument("command", choices=["info", "center", "move", "sweep"])
    parser.add_argument("axis", nargs="?", choices=["pan", "tilt"])
    parser.add_argument("angle", nargs="?", type=float)
    parser.add_argument("--driver", choices=["pca9685", "window", "memory"])
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    config = load_config(args.config).head
    if args.driver:
        config = config.model_copy(update={"driver": args.driver})
    driver = pick_driver(config)

    if args.command == "info":
        info(config, driver)
        return
    if args.command == "move" and (args.axis is None or args.angle is None):
        parser.error("move needs an axis and an angle, e.g. `move pan 120`")

    servos = make_servos(config)
    if servos is None:
        print("head.driver is none: nothing to move")
        return
    try:
        if args.command == "center":
            print("Both servos to 90 degrees. If the arms aren't fitted yet, fit them now:")
            print("pan arm pointing straight ahead, tilt arm level.")
            for axis in (config.pan, config.tilt):
                servos.set_pulse(axis.channel, pulse_for(axis, 90))
            hold(servos, config)
        elif args.command == "move":
            axis = config.pan if args.axis == "pan" else config.tilt
            pulse = pulse_for(axis, args.angle)
            print(f"{args.axis} -> {args.angle:g} degrees ({pulse:.0f} us)")
            servos.set_pulse(axis.channel, pulse)
            hold(servos, config)
        elif args.command == "sweep":
            sweep(servos, config)
    finally:
        servos.close()


if __name__ == "__main__":
    main()
