from pathlib import Path

from companion.config import DisplayConfig
from companion.face.display import Display, MemoryDisplay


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
