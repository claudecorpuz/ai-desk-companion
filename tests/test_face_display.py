import pytest
from PIL import Image
from pydantic import ValidationError

from companion.config import DisplayConfig, load_config
from companion.face.display import MemoryDisplay
from companion.face.factory import make_display, pick_driver
from companion.face.gc9a01 import to_rgb565


def solid(colour, size=(2, 2)):
    return Image.new("RGB", size, colour)


@pytest.mark.parametrize("colour, expected", [
    ((255, 255, 255), 0xFFFF),  # white: every bit on
    ((0, 0, 0), 0x0000),
    ((255, 0, 0), 0xF800),      # red:   11111 000000 00000
    ((0, 255, 0), 0x07E0),      # green: 00000 111111 00000
    ((0, 0, 255), 0x001F),      # blue:  00000 000000 11111
])
def test_rgb565_packs_each_colour(colour, expected):
    data = to_rgb565(solid(colour))
    assert len(data) == 2 * 2 * 2  # 4 pixels, 2 bytes each
    assert data[:2] == expected.to_bytes(2, "big")  # big-endian: high byte first


def test_rgb565_keeps_pixel_order():
    img = solid((0, 0, 0))
    img.putpixel((1, 0), (255, 0, 0))  # second pixel of the first row
    data = to_rgb565(img)
    assert data[0:2] == b"\x00\x00"
    assert data[2:4] == b"\xf8\x00"


def test_display_defaults_match_the_waveshare_wiring():
    config = DisplayConfig()
    assert (config.pins.dc, config.pins.rst, config.pins.bl) == (25, 27, 18)
    assert (config.width, config.height, config.shape) == (240, 240, "round")


def test_display_rotation_must_be_a_right_angle():
    with pytest.raises(ValidationError):
        DisplayConfig(rotation=45)


def test_real_config_has_a_display():
    assert load_config().display.width > 0


def test_auto_picks_window_without_spi(tmp_path):
    # spi_bus 99 never exists, so auto must fall back to the window
    assert pick_driver(DisplayConfig(driver="auto", spi_bus=99)) == "window"
    assert pick_driver(DisplayConfig(driver="gc9a01")) == "gc9a01"


def test_memory_display_keeps_frames():
    display = make_display(DisplayConfig(driver="memory", width=10, height=8, shape="rect"))
    assert isinstance(display, MemoryDisplay)
    display.show(solid("red", (10, 8)))
    display.set_brightness(30)
    display.close()
    assert len(display.frames) == 1 and display.brightness == 30 and display.closed
