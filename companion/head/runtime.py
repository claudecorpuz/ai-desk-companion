"""Start and stop the whole head (servos + Head + HeadController) in one go, like Face."""
import asyncio
from collections.abc import Callable

from companion.config import AppConfig
from companion.events import EventBus
from companion.head.controller import HeadController
from companion.head.factory import make_servos, pick_driver
from companion.head.head import Head
from companion.head.servos import Servos

PARK_S = 1.0  # time allowed to ease back to the middle before the servos relax at shutdown


class HeadRuntime:
    def __init__(self, servos: Servos, head: Head, controller: HeadController):
        self.servos, self.head, self.controller = servos, head, controller
        self._tasks = [asyncio.create_task(head.run()), asyncio.create_task(controller.run())]

    @classmethod
    def start(cls, config: AppConfig, bus: EventBus,
              report: Callable[[str], None] = print) -> "HeadRuntime | None":
        """Call from inside the asyncio loop. None if there's no head (driver: none, or the
        servo board didn't start): July still talks and shows his face."""
        driver = pick_driver(config.head)
        if driver == "none":
            return None
        try:
            servos = make_servos(config.head)
        except Exception as error:
            report(f"[head] the {driver} servos didn't start ({error}); carrying on without a head")
            return None
        if servos is None:
            return None
        head = Head(servos, config.head, report=report)
        controller = HeadController(bus, head, config.head)
        return cls(servos, head, controller)

    async def close(self) -> None:
        """Ease back to the middle, then relax the servos and let go of the board."""
        self.controller.stop()
        self.head.center(speed_dps=60)
        await asyncio.sleep(PARK_S)
        self.head.stop()
        await asyncio.wait(self._tasks, timeout=2)
        self.servos.close()
