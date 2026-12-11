"""Start and stop July's vision (camera + face finder + recogniser + controller) in one go,
like Face and HeadRuntime."""
import asyncio
from collections.abc import Callable

from companion.config import AppConfig
from companion.events import EventBus
from companion.vision.controller import VisionController
from companion.vision.factory import make_camera
from companion.vision.models import SFACE, YUNET, model_path


class VisionRuntime:
    def __init__(self, camera, controller: VisionController):
        self.camera, self.controller = camera, controller
        self._task = asyncio.create_task(controller.run())

    @classmethod
    def start(cls, config: AppConfig, bus: EventBus, lean: Callable[[], float] = lambda: 0.0,
              report: Callable[[str], None] = print) -> "VisionRuntime | None":
        """Call from inside the asyncio loop. None if vision is off, there's no camera or the
        models are missing: July still talks, he just can't see."""
        vision = config.vision
        if not vision.enabled or vision.driver == "none":
            return None
        try:
            from companion.vision.detector import FaceDetector
            from companion.vision.recognizer import FaceRecognizer, KnownFaces

            detector = FaceDetector(model_path(vision.models_dir, YUNET), vision.detect_score)
            recognizer = FaceRecognizer(model_path(vision.models_dir, SFACE))
            known = KnownFaces(vision.faces_dir).load()
        except Exception as error:
            report(f"[vision] didn't start ({error}); carrying on without vision")
            return None
        camera = make_camera(vision, report)
        if camera is None:
            return None
        report(f"[vision] knows: {', '.join(known) or 'nobody yet (python -m companion.vision enrol <name>)'}")
        controller = VisionController(bus, camera, detector, vision, recognizer, known,
                                      lean=lean, report=report)
        return cls(camera, controller)

    async def close(self) -> None:
        self.controller.stop()
        await asyncio.wait([self._task], timeout=2)
        self.camera.close()
