"""Try July's face.

  python -m companion.face test    colour fills, test pattern, frame speed, backlight fade
  python -m companion.face sheet   all moods side by side -> data/face-sheet.png
  python -m companion.face moods   show each mood on the display for 2 seconds
  python -m companion.face demo    the animated face: moods, blinking, glancing, talking
  python -m companion.face touch   print each tap, double tap, long press and swipe (Ctrl+C stops)
  python -m companion.face pet     the living face (and head) reacting to touches, no voice (Ctrl+C stops)

Uses the real screen on the Pi and a preview window on the PC (display.driver: auto);
--driver overrides it.
"""
import argparse
import asyncio
import time
from pathlib import Path

from PIL import Image, ImageDraw

from companion.config import AppConfig, DisplayConfig, load_config
from companion.events import EventBus, State, StateChanged, Touched
from companion.face.animator import Animator
from companion.face.display import Display
from companion.face.expression import MOODS
from companion.face.factory import make_display, make_touch, pick_driver, pick_touch_driver
from companion.face.render import FaceRenderer
from companion.face.runtime import Face
from companion.face.touch import TouchEvent

SHEET = Path("data/face-sheet.png")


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


def make_sheet(config: DisplayConfig, columns: int = 3) -> Path:
    """Every mood in a grid with its name underneath, with the round screen's edge drawn."""
    renderer = FaceRenderer(config.width, config.height)
    w, h, label = config.width, config.height, 30
    rows = -(-len(MOODS) // columns)  # ceiling division
    sheet = Image.new("RGB", (columns * w, rows * (h + label)), (40, 40, 40))
    mask = Image.new("L", (w, h), 0)
    if config.shape == "round":
        ImageDraw.Draw(mask).ellipse((0, 0, w - 1, h - 1), fill=255)
    else:
        mask.paste(255, (0, 0, w, h))
    d = ImageDraw.Draw(sheet)
    for i, (name, expression) in enumerate(MOODS.items()):
        x, y = (i % columns) * w, (i // columns) * (h + label)
        sheet.paste(renderer.render(expression), (x, y), mask)
        d.text((x + w // 2, y + h + label // 2), name, fill="white", anchor="mm", font_size=18)
    SHEET.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(SHEET)
    return SHEET


def show_moods(display: Display) -> None:
    renderer = FaceRenderer(display.width, display.height)
    for name, expression in MOODS.items():
        print(name)
        display.show(renderer.render(expression))
        time.sleep(2)


def try_touch(display: Display, app_config, raw: bool = False) -> None:
    """Show July's face and print every gesture until Ctrl+C (or the window is closed).
    raw: also print every report the chip sends (gesture, fingers, X hi/lo, Y hi/lo)."""
    driver = pick_touch_driver(app_config.touch, pick_driver(app_config.display))
    touch = make_touch(app_config.touch, app_config.display, display)
    if touch is None:
        print("No touch (touch.driver resolves to none)")
        return
    display.show(FaceRenderer(display.width, display.height).render(MOODS["neutral"]))
    start = time.monotonic()

    def on_touch(event: TouchEvent) -> None:  # runs on the driver's thread; print is fine
        print(f"{time.monotonic() - start:7.2f} s  {event.gesture.value:<12} "
              f"x={event.x:3d} y={event.y:3d}", flush=True)

    print(f"Touch: {driver} ({getattr(touch, 'chip', 'mouse clicks')}). "
          "Tap, double tap, hold, swipe. Ctrl+C stops.")
    if raw and hasattr(touch, "on_raw"):
        def on_raw(data: list[int]) -> None:
            print(f"{time.monotonic() - start:7.2f} s  raw " + " ".join(f"{b:02X}" for b in data),
                  flush=True)
        touch.on_raw = on_raw
    touch.start(on_touch)
    try:
        while getattr(display, "open", True):
            time.sleep(0.2)
    except KeyboardInterrupt:
        print()
    finally:
        touch.close()


async def pet(config: AppConfig) -> None:
    """The whole face (animator + controller + touch) and the head on an idle July, without the
    voice. Tap, double tap, hold, swipe; on the PC, use the mouse on the window."""
    from companion.head.runtime import HeadRuntime

    bus = EventBus()
    bus.subscribe(Touched, lambda e: print(f"{e.gesture:<12} x={e.x:3d} y={e.y:3d}"))
    face = Face.start(config, bus)
    if face is None:
        print("No face (display.driver resolves to none)")
        return
    if face.touch is None:
        print("No touch: the face will just idle")
    head = HeadRuntime.start(config, bus)
    bus.publish(StateChanged(State.IDLE))  # what the orchestrator does at start
    print("Touch July. Ctrl+C stops.")
    try:
        while getattr(face.display, "open", True):  # the PC window can be closed
            await asyncio.sleep(0.2)
    finally:
        if head:
            await head.close()
        await face.close()


async def demo(display: Display, face_config) -> None:
    """Each mood for a few seconds: quiet first (blinks, glances), then talking."""
    animator = Animator(display, face_config)
    task = asyncio.create_task(animator.run())
    start = time.perf_counter()
    try:
        for round_ in range(2):
            for mood in MOODS:
                animator.set_mood(mood)
                print(f"{mood}: listening...", end="", flush=True)
                await asyncio.sleep(2.5)
                animator.set_talking(True)
                print(" talking")
                await asyncio.sleep(2.0)
                animator.set_talking(False)
            seconds = time.perf_counter() - start
            drawn = max(1, animator.frames_drawn)
            print(f"-- {drawn / seconds:.1f} frames/s drawn (others skipped: nothing moved), "
                  f"{animator.draw_seconds / drawn * 1000:.1f} ms to draw + send each")
    finally:
        animator.stop()
        await task


def main() -> None:
    p = argparse.ArgumentParser(description="Try July's face")
    p.add_argument("command", choices=["test", "sheet", "moods", "demo", "touch", "pet"])
    p.add_argument("--driver", choices=["gc9a01", "window"], help="override display.driver")
    p.add_argument("--raw", action="store_true", help="touch: also print the chip's raw reports")
    a = p.parse_args()

    app_config = load_config()
    config = app_config.display
    if a.command == "sheet":
        print(f"Saved {make_sheet(config)}")
        return
    if a.driver:
        config = config.model_copy(update={"driver": a.driver})
    if a.command == "pet":  # Face.start opens the display itself
        try:
            asyncio.run(pet(app_config.model_copy(update={"display": config})))
        except KeyboardInterrupt:
            pass
        print("Done.")
        return
    print(f"Display: {pick_driver(config)} ({config.width}x{config.height}, {config.shape})")
    display = make_display(config)
    try:
        if a.command == "test":
            run_test(display)
        elif a.command == "moods":
            show_moods(display)
        elif a.command == "touch":
            try_touch(display, app_config, a.raw)
        else:
            asyncio.run(demo(display, app_config.face))
        print("Done.")
    finally:
        display.close()


if __name__ == "__main__":
    main()
