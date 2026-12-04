"""Try July's head servos.

  python -m companion.head info               which driver, and whether the servo board answers
  python -m companion.head center             both servos to 90 degrees and hold (fit the arms now)
  python -m companion.head move pan 120       one servo to an angle and hold
  python -m companion.head sweep              gentle 70..110 degree sweep on each axis
  python -m companion.head demo               smooth looks around, nods and a shake, using Head
  python -m companion.head conversation       the head reacting to a pretend conversation and touches
  python -m companion.head calibrate          find each servo's centre, safe limits and direction

Uses the servo board on the Pi and a preview window on the PC (head.driver: auto);
--driver overrides it. Servos hold until you press Enter, then relax.
"""
import argparse
import asyncio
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


async def demo(servos: Servos, config: HeadConfig) -> None:
    """Head in action: every look eases in and out, and the servos relax when still."""
    from companion.head.head import Head

    head = Head(servos, config)
    task = asyncio.create_task(head.run())
    steps = [
        ("look to his right", dict(pan=30), 1.2),
        ("look to his left", dict(pan=-30), 1.5),
        ("look up", dict(pan=0, tilt=20), 1.2),
        ("look down", dict(tilt=-15), 1.2),
        ("back to the middle", dict(pan=0, tilt=0), 1.0),
        ("past the limit (held at the limit)", dict(pan=90), 1.5),
        ("quick glance, faster than usual", dict(pan=-10, speed_dps=200), 0.6),
    ]
    for text, where, wait in steps:
        print(text)
        head.look(**where)
        await asyncio.sleep(wait)
    print("nod")
    for tilt in (8, -4, 6, 0):
        head.look(tilt=tilt, speed_dps=160)
        await asyncio.sleep(0.25)
    print("shake")
    for pan in (-12, 12, -8, 0):
        head.look(pan=pan, speed_dps=200)
        await asyncio.sleep(0.25)
    print(f"still: servos relax after {config.relax_after_s:g} s")
    await asyncio.sleep(config.relax_after_s + 0.5)
    head.stop()
    await task


async def conversation(servos: Servos, config: HeadConfig) -> None:
    """Plays the events a real conversation sends, so you can watch HeadController react."""
    from companion.events import (EventBus, Glanced, Problem, State, StateChanged, Touched,
                                  WakeHeard)
    from companion.head.controller import HeadController
    from companion.head.head import Head

    bus = EventBus()
    head = Head(servos, config)
    controller = HeadController(bus, head, config)
    tasks = [asyncio.create_task(head.run()), asyncio.create_task(controller.run())]
    script = [
        ("idle", StateChanged(State.IDLE), 1.0),
        ("eyes glance to your right -> he turns to his left", Glanced(0.6, -0.2), 1.5),
        ("eyes back to the middle", Glanced(0.0, 0.0), 1.0),
        ("'hey July' -> perks up", WakeHeard(0.9), 0.4),
        ("listening: chin up, looking at you", StateChanged(State.LISTENING), 2.0),
        ("thinking: looks up and aside", StateChanged(State.THINKING), 2.0),
        ("speaking: small nods", StateChanged(State.SPEAKING), 5.0),
        ("back to idle", StateChanged(State.IDLE), 1.5),
        ("tap -> wiggle", Touched("tap", 120, 120), 1.2),
        ("double tap -> bounce", Touched("double_tap", 120, 120), 1.2),
        ("long press -> leans in", Touched("long_press", 120, 120), 3.2),
        ("swipe left -> turns to his right", Touched("swipe_left", 120, 120), 2.0),
        ("a problem -> droops", Problem("demo", "pretend"), 2.5),
    ]
    for text, event, wait in script:
        print(text)
        bus.publish(event)
        await asyncio.sleep(wait)
    print(f"still: servos relax after {config.relax_after_s:g} s")
    await asyncio.sleep(config.relax_after_s + 0.5)
    head.stop()
    controller.stop()
    await asyncio.gather(*tasks)


def main() -> None:
    parser = argparse.ArgumentParser(description="Try July's head servos")
    parser.add_argument("command", choices=["info", "center", "move", "sweep", "demo", "conversation",
                                            "calibrate"])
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
        elif args.command == "demo":
            asyncio.run(demo(servos, config))
        elif args.command == "conversation":
            asyncio.run(conversation(servos, config))
        elif args.command == "calibrate":
            from pathlib import Path

            from companion.head.calibrate import calibrate

            calibrate(servos, config, Path(args.config))
    finally:
        servos.close()


if __name__ == "__main__":
    main()
