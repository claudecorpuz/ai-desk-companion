"""PC preview: shows July's face in a window, so the face can be designed without the Pi.

Tkinter (built into Python) can only be used from the thread that created it,
while July's app runs on asyncio. So the window lives on its own thread, and
show() just drops the newest frame in a one-slot mailbox that the window
checks 60 times a second.
"""
import gc
import queue
import threading

from PIL import Image, ImageDraw, ImageEnhance

from companion.config import DisplayConfig

BEZEL = (40, 40, 40)  # colour outside the round screen, like the module's black border


class WindowDisplay:
    def __init__(self, config: DisplayConfig, title: str = "July"):
        self.width, self.height, self.shape = config.width, config.height, config.shape
        self.scale = config.window_scale
        self.brightness = float(config.brightness)
        self._mailbox: queue.Queue[Image.Image] = queue.Queue(maxsize=1)
        self._ready = threading.Event()
        self.open = True
        self._mask = self._round_mask() if self.shape == "round" else None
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
                photo = ImageTk.PhotoImage(frame)  # keep a reference or Tk shows nothing
                label.configure(image=photo)
            except queue.Empty:
                pass
            root.after(16, poll)

        def closed_by_user() -> None:
            self.open = False

        root.protocol("WM_DELETE_WINDOW", closed_by_user)
        self._ready.set()
        poll()
        root.mainloop()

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
