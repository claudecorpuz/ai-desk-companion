"""Start and stop the whole face (display + animator + controller) in one go."""
import asyncio
from collections.abc import Callable

from companion.config import AppConfig
from companion.events import EventBus
from companion.face.animator import Animator
from companion.face.controller import FaceController
from companion.face.display import Display
from companion.face.factory import make_display, pick_driver


class Face:
    def __init__(self, display: Display, animator: Animator, controller: FaceController):
        self.display, self.animator, self.controller = display, animator, controller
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
        return cls(display, animator, FaceController(bus, animator, config.face))

    async def close(self) -> None:
        self.animator.stop()
        self.controller.stop()
        # Let the last frame finish sending before the screen is switched off
        await asyncio.wait(self._tasks, timeout=2)
        self.display.close()
