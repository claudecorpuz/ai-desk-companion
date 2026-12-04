from pathlib import Path

from companion.config import HeadConfig
from companion.head.servos import MemoryServos, Servos


def pick_driver(config: HeadConfig) -> str:
    """auto = the servo board if this machine has the I2C bus (the Pi), else a preview window."""
    if config.driver != "auto":
        return config.driver
    return "pca9685" if Path(f"/dev/i2c-{config.i2c_bus}").exists() else "window"


def make_servos(config: HeadConfig) -> Servos | None:
    """None = no head (driver: none): July works without one."""
    driver = pick_driver(config)
    # Imports inside each branch: the PC never loads smbus2, the Pi never loads Tk
    if driver == "pca9685":
        from companion.head.pca9685 import PCA9685Servos

        return PCA9685Servos(config)
    if driver == "window":
        from companion.head.window import WindowServos

        return WindowServos(config)
    if driver == "memory":
        return MemoryServos()
    return None
