"""Try July's display.  python -m companion.face test [--driver window|gc9a01]

test: colour fills, a test pattern, frame speed, backlight fade. Uses the real
screen on the Pi and a preview window on the PC (display.driver: auto).
Steps 3 and 4 add `sheet` (all moods) and `demo` (animation).
"""
import argparse
import time

from PIL import Image, ImageDraw

from companion.config import load_config
from companion.face.display import Display
from companion.face.factory import make_display, pick_driver


def test_pattern(width: int, height: int) -> Image.Image:
    img = Image.new("RGB", (width, height), "black")
    d = ImageDraw.Draw(img)
    s = min(width, height)
    d.ellipse((2, 2, width - 3, height - 3), outline="white", width=3)  # touches the round edge
    q = s // 6  # square size
    d.rectangle((s * 0.21, s * 0.21, s * 0.21 + q, s * 0.21 + q), fill="red")    # top-left RED
    d.rectangle((s * 0.79 - q, s * 0.21, s * 0.79, s * 0.21 + q), fill="lime")   # top-right GREEN
    d.rectangle((s * 0.21, s * 0.79 - q, s * 0.21 + q, s * 0.79), fill="blue")   # bottom-left BLUE
    d.text((width // 2, height // 2), "July", fill="white", anchor="mm", font_size=s // 8)
    return img


def run_test(display: Display) -> None:
    size = (display.width, display.height)
    for name in ("red", "lime", "blue", "white"):
        print(f"Filling {name}...")
        display.show(Image.new("RGB", size, name))
        time.sleep(1)

    print("Test pattern: white ring at the edge, RED top-left, GREEN top-right, "
          "BLUE bottom-left, 'July' in the middle")
    frame = test_pattern(*size)
    start = time.perf_counter()
    for _ in range(20):
        display.show(frame)
    each = (time.perf_counter() - start) / 20
    print(f"One full frame: {each * 1000:.1f} ms (max ~{1 / each:.0f} frames/s)")

    time.sleep(2)
    print("Backlight fade 100% -> 10% -> 100%")
    for percent in list(range(100, 9, -5)) + list(range(10, 101, 5)):
        display.set_brightness(percent)
        time.sleep(0.05)
    time.sleep(1)


def main() -> None:
    p = argparse.ArgumentParser(description="Try July's display")
    p.add_argument("command", choices=["test"])
    p.add_argument("--driver", choices=["gc9a01", "window"], help="override display.driver")
    a = p.parse_args()

    config = load_config().display
    if a.driver:
        config = config.model_copy(update={"driver": a.driver})
    print(f"Display: {pick_driver(config)} ({config.width}x{config.height}, {config.shape})")
    display = make_display(config)
    try:
        run_test(display)
        print("Done.")
    finally:
        display.close()


if __name__ == "__main__":
    main()
