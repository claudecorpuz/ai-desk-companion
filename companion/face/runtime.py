"""Start and stop the whole face (display + touch + animator + controller) in one go."""
import asyncio
from collections.abc import Callable

from companion.config import AppConfig
from companion.events import EventBus, Glanced, Touched
from companion.face.animator import Animator
from companion.face.controller import FaceController
from companion.face.display import Display
from companion.face.factory import make_display, make_touch, pick_driver
from companion.face.touch import Touch, TouchEvent, call_on_loop


class Face:
    def __init__(self, display: Display, animator: Animator, controller: FaceController,
                 touch: Touch | None = None):
        self.display, self.animator, self.controller = display, animator, controller
        self.touch = touch
        self._tasks = [asyncio.create_task(animator.run()), asyncio.create_task(controller.run())]

    @classmethod
    def start(cls, config: AppConfig, bus: EventBus,
              report: Callable[[str], None] = print) -> "Face | None":
        """Call from inside the asyncio loop. None if there's no face (driver: none, or the
        screen failed): July still talks, he just doesn't show it."""
        driver = pick_driver(config.display)
        if driver == "none":
            return None
        try:
            display = make_display(config.display)
        except Exception as error:
            report(f"[face] the {driver} display didn't start ({error}); carrying on without a face")
            return None
        animator = Animator(display, config.face, report=report)
        animator.on_glance = lambda x, y: bus.publish(Glanced(x, y))  # the head turns along
        controller = FaceController(bus, animator, config.face)
        touch = cls._start_touch(config, bus, display, report)
        return cls(display, animator, controller, touch)

    @staticmethod
    def _start_touch(config: AppConfig, bus: EventBus, display: Display,
                     report: Callable[[str], None]) -> Touch | None:
        """Touches become Touched events on the bus. A broken touch chip only costs the
        reactions: July keeps his face."""
        try:
            touch = make_touch(config.touch, config.display, display)
        except Exception as error:
            report(f"[face] touch didn't start ({error}); carrying on without it")
            return None
        if touch is None:
            return None

        def publish(event: TouchEvent) -> None:  # runs on the asyncio loop, thanks to call_on_loop
            bus.publish(Touched(event.gesture.value, event.x, event.y))

        touch.start(call_on_loop(asyncio.get_running_loop(), publish))
        return touch

    async def close(self) -> None:
        if self.touch:
            self.touch.close()  # first, so no touch arrives for a face that's closing
        self.animator.stop()
        self.controller.stop()
        # Let the last frame finish sending before the screen is switched off
        await asyncio.wait(self._tasks, timeout=2)
        self.display.close()
