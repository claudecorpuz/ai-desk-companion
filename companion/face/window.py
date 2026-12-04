"""PC preview: shows July's face in a window, so the face can be designed without the Pi.

Tkinter (built into Python) can only be used from the thread that created it,
while July's app runs on asyncio. So the window lives on its own thread, and
show() just drops the newest frame in a one-slot mailbox that the window
checks 60 times a second.

Mouse clicks on the window stand in for touches (see WindowTouch), so touch reactions
can be tried on the PC: click = tap, two quick clicks = double tap, hold ~1 s = long
press, drag = swipe.
"""
import gc
import queue
import threading

from PIL import Image, ImageDraw, ImageEnhance

from companion.config import DisplayConfig
from companion.face.touch import Gesture, OnTouch, TouchEvent

BEZEL = (40, 40, 40)  # colour outside the round screen, like the module's black border
LONG_PRESS_S = 0.8     # hold at least this long = long press (touch.long_press_s overrides)
DOUBLE_TAP_S = 0.3     # a second click within this = double tap
SWIPE_PX = 25          # drag further than this (screen pixels) = swipe


def classify(dx: float, dy: float, held_s: float, long_press_s: float = LONG_PRESS_S) -> Gesture:
    """One press-and-release of the mouse -> a gesture (double taps are found later)."""
    if max(abs(dx), abs(dy)) >= SWIPE_PX:
        if abs(dx) > abs(dy):
            return Gesture.SWIPE_RIGHT if dx > 0 else Gesture.SWIPE_LEFT
        return Gesture.SWIPE_DOWN if dy > 0 else Gesture.SWIPE_UP  # screen y grows downwards
    return Gesture.LONG_PRESS if held_s >= long_press_s else Gesture.TAP


class WindowDisplay:
    def __init__(self, config: DisplayConfig, title: str = "July",
                 position: tuple[int, int] = (40, 40)):
        self.width, self.height, self.shape = config.width, config.height, config.shape
        self.scale = config.window_scale
        self.brightness = float(config.brightness)
        self._mailbox: queue.Queue[Image.Image] = queue.Queue(maxsize=1)
        self._ready = threading.Event()
        self.open = True
        self._mask = self._round_mask() if self.shape == "round" else None
        self.on_touch: OnTouch | None = None  # set by WindowTouch; called on the Tk thread
        self.long_press_s = LONG_PRESS_S
        self._position = position  # where on the screen (pixels from the top-left)
        self._thread = threading.Thread(target=self._run, args=(title,), daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5)

    def _round_mask(self) -> Image.Image:
        """White inside the circle, black outside: the pixels a round screen really has."""
        mask = Image.new("L", (self.width, self.height), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, self.width - 1, self.height - 1), fill=255)
        return mask

    def _run(self, title: str) -> None:
        self._tk_loop(title)
        # Tk objects must also be cleaned up by this thread, or Tk complains on exit
        gc.collect()

    def _tk_loop(self, title: str) -> None:
        import tkinter as tk

        from PIL import ImageTk

        root = tk.Tk()
        root.title(title)
        root.resizable(False, False)
        root.geometry(f"+{self._position[0]}+{self._position[1]}")
        # Started from a terminal, a Tk window can open behind it: bring it to the front once
        root.lift()
        root.attributes("-topmost", True)
        root.after(500, lambda: root.attributes("-topmost", False))
        label = tk.Label(root, bg="#282828", bd=0)
        label.pack()
        photo = None

        def poll() -> None:
            nonlocal photo
            if not self.open:
                root.destroy()
                return
            try:
                frame = self._mailbox.get_nowait()
                photo = ImageTk.PhotoImage(frame, master=root)  # keep a reference or Tk shows nothing
                # master=root: with two windows (face + head preview), each image must belong
                # to its own window, not to whichever Tk started first
                label.configure(image=photo)
            except queue.Empty:
                pass
            root.after(16, poll)

        def closed_by_user() -> None:
            self.open = False

        root.protocol("WM_DELETE_WINDOW", closed_by_user)
        self._bind_mouse(root, label)
        self._ready.set()
        poll()
        root.mainloop()

    def _bind_mouse(self, root, label) -> None:
        """Turn mouse presses on the face into touch gestures."""
        import time

        pressed = {}           # where and when the button went down
        waiting_tap = [None]   # (after-id, event) of a tap that might become a double tap

        def send(event: TouchEvent) -> None:
            if self.on_touch:
                self.on_touch(event)

        def down(e) -> None:
            pressed.update(x=e.x, y=e.y, t=time.monotonic())

        def up(e) -> None:
            if not pressed:
                return
            dx, dy = (e.x - pressed["x"]) / self.scale, (e.y - pressed["y"]) / self.scale
            gesture = classify(dx, dy, time.monotonic() - pressed["t"], self.long_press_s)
            x, y = int(pressed["x"] / self.scale), int(pressed["y"] / self.scale)
            pressed.clear()
            if gesture is not Gesture.TAP:
                send(TouchEvent(gesture, x, y))
                return
            if waiting_tap[0]:  # second tap in time: it's a double tap
                root.after_cancel(waiting_tap[0][0])
                waiting_tap[0] = None
                send(TouchEvent(Gesture.DOUBLE_TAP, x, y))
                return
            # Hold the tap back a moment in case a second one follows
            tap = TouchEvent(Gesture.TAP, x, y)

            def single() -> None:
                waiting_tap[0] = None
                send(tap)

            waiting_tap[0] = (root.after(int(DOUBLE_TAP_S * 1000), single), tap)

        label.bind("<ButtonPress-1>", down)
        label.bind("<ButtonRelease-1>", up)

    def show(self, image: Image.Image) -> None:
        if not self.open:
            return
        if image.size != (self.width, self.height):
            raise ValueError(f"Frame is {image.size}, screen is {(self.width, self.height)}")
        frame = image.convert("RGB")
        if self.brightness < 100:  # pretend backlight
            frame = ImageEnhance.Brightness(frame).enhance(self.brightness / 100)
        if self._mask is not None:  # hide what a round screen can't show
            frame = Image.composite(frame, Image.new("RGB", frame.size, BEZEL), self._mask)
        if self.scale != 1:
            frame = frame.resize((self.width * self.scale, self.height * self.scale),
                                 Image.Resampling.NEAREST)  # NEAREST: see the real pixels
        try:
            self._mailbox.get_nowait()  # throw away a frame the window hasn't drawn yet
        except queue.Empty:
            pass
        self._mailbox.put_nowait(frame)

    def set_brightness(self, percent: float) -> None:
        self.brightness = max(0.0, min(100.0, percent))

    def close(self) -> None:
        self.open = False
        self._thread.join(timeout=2)


class WindowTouch:
    """Touch for the PC: mouse clicks on a WindowDisplay's face."""

    def __init__(self, window: WindowDisplay, long_press_s: float = LONG_PRESS_S):
        self.window = window
        window.long_press_s = long_press_s or 2.0  # 0 = act like the chip, which takes ~2 s

    def start(self, on_touch: OnTouch) -> None:
        self.window.on_touch = on_touch

    def close(self) -> None:
        self.window.on_touch = None
