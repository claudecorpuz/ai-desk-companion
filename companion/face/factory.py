from pathlib import Path

from companion.config import DisplayConfig, TouchConfig
from companion.face.display import Display, MemoryDisplay
from companion.face.touch import MemoryTouch, Touch


def pick_driver(config: DisplayConfig) -> str:
    """auto = the real screen if this machine has the SPI device, else a window."""
    if config.driver != "auto":
        return config.driver
    spi = Path(f"/dev/spidev{config.spi_bus}.{config.spi_device}")
    return "gc9a01" if spi.exists() else "window"


def make_display(config: DisplayConfig) -> Display:
    driver = pick_driver(config)
    # Imports inside each branch: the PC never loads lgpio, the Pi never loads Tk
    if driver == "gc9a01":
        from companion.face.gc9a01 import GC9A01Display

        return GC9A01Display(config)
    if driver == "window":
        from companion.face.window import WindowDisplay

        return WindowDisplay(config)
    return MemoryDisplay(config.width, config.height, config.shape)


def pick_touch_driver(config: TouchConfig, display_driver: str) -> str:
    """auto follows the display: the touch chip is part of the round screen module, and
    on the PC the window takes mouse clicks. Any other display (memory, none) = no touch."""
    if config.driver != "auto":
        return config.driver
    if display_driver == "gc9a01" and Path(f"/dev/i2c-{config.i2c_bus}").exists():
        return "cst816s"
    return "window" if display_driver == "window" else "none"


def make_touch(config: TouchConfig, display_config: DisplayConfig, display: Display) -> Touch | None:
    """None = no touch (driver: none). The display is needed because on the PC the
    'touch screen' is the preview window."""
    driver = pick_touch_driver(config, pick_driver(display_config))
    if driver == "cst816s":
        from companion.face.cst816s import CST816STouch

        return CST816STouch(config, display_config.rotation, display_config.width,
                            display_config.height)
    if driver == "window":
        from companion.face.window import WindowDisplay, WindowTouch

        if not isinstance(display, WindowDisplay):
            raise ValueError("touch.driver: window needs display.driver: window")
        return WindowTouch(display, config.long_press_s)
    if driver == "memory":
        return MemoryTouch()
    return None
