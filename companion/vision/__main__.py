"""Try July's eyes (the camera, not the face).

  python -m companion.vision models   download the face models (YuNet, SFace) and check them
  python -m companion.vision test     show what the camera sees, with frames per second
  python -m companion.vision detect   the same, with boxes on the faces found and how long it took
  python -m companion.vision enrol claude          learn a face from the camera (10 shots)
  python -m companion.vision enrol claude --path data/faces-photos/claude   ... or from photos
  python -m companion.vision recognise             live: name and similarity on each face
  python -m companion.vision faces                 who July knows
  python -m companion.vision forget claude         delete a face
  python -m companion.vision follow                the head turns towards the biggest face

Camera: the Pi camera, else a webcam, else the pictures in vision.files_path (vision.driver: auto).
--driver and --path override it, e.g. --driver files --path data/test-images
Close the window or press Ctrl+C to stop.
"""
import argparse
import time
from pathlib import Path

from companion.config import load_config
from companion.vision.factory import make_camera
from companion.vision.models import SFACE, YUNET, download, model_path


def run_loop(camera, scale: float, detector=None) -> None:
    from companion.vision.preview import VisionPreview, draw_faces, to_image

    preview = VisionPreview(camera.width, camera.height, scale)
    frames, started, detect_ms, last_count = 0, time.perf_counter(), 0.0, None
    try:
        while preview.open:
            frame = camera.read()
            if frame is None:
                time.sleep(0.05)
                continue
            image = to_image(frame)
            if detector is not None:
                t = time.perf_counter()
                faces = detector.find(frame)
                detect_ms += (time.perf_counter() - t) * 1000
                draw_faces(image, faces)
                if len(faces) != last_count:
                    print(f"{len(faces)} face(s)" + "".join(f"  [{f.score:.2f} at {f.centre[0]:.0f},"
                                                            f"{f.centre[1]:.0f}]" for f in faces))
                    last_count = len(faces)
            preview.show(image)
            frames += 1
            if time.perf_counter() - started >= 5:
                secs = time.perf_counter() - started
                extra = f", finding faces {detect_ms / frames:.1f} ms each" if detector else ""
                print(f"{frames / secs:.1f} frames/s{extra}")
                frames, started, detect_ms = 0, time.perf_counter(), 0.0
            time.sleep(0.03)  # ~30 a second at most: plenty for a preview
    except KeyboardInterrupt:
        pass
    finally:
        preview.close()


def run_enrol(config, name: str, path: Path | None) -> None:
    from companion.vision import enrol
    from companion.vision.detector import FaceDetector
    from companion.vision.recognizer import FaceRecognizer, KnownFaces

    detector = FaceDetector(model_path(config.models_dir, YUNET), config.detect_score)
    recognizer = FaceRecognizer(model_path(config.models_dir, SFACE))
    if path is not None and path.is_dir():
        print(f"Learning {name} from the photos in {path}:")
        shots = enrol.from_folder(path, detector, recognizer)
    else:
        camera = make_camera(config)
        if camera is None:
            raise SystemExit("No camera to look through.")
        from companion.vision.preview import VisionPreview, draw_faces, to_image
        from PIL import ImageDraw

        preview = VisionPreview(camera.width, camera.height, config.window_scale,
                                title=f"Enrolling {name}")
        want = config.enrol_shots
        print(f"Look at the camera, alone. Turn your head a little and change expression "
              f"between shots. Taking {want}.")

        def on_frame(frame, faces, taken) -> bool:
            image = to_image(frame)
            draw_faces(image, faces)
            ImageDraw.Draw(image).text((8, 8), f"{taken}/{want}", fill=(255, 255, 255), font_size=24)
            preview.show(image)
            return preview.open

        try:
            shots = enrol.from_camera(camera, detector, recognizer, want, on_frame)
        except KeyboardInterrupt:
            shots = []
        finally:
            preview.close()
            camera.close()
    if not shots:
        raise SystemExit("No good shots, nothing saved.")
    mean, worst = enrol.summarise(shots)
    saved = KnownFaces(config.faces_dir).save(name, mean)
    print(f"Saved {saved} from {len(shots)} shot(s). Least alike shot vs the average: {worst:.2f}"
          + ("  (low: try again with better light, one face only)" if worst < 0.6 else ""))


def run_recognise(config) -> None:
    from companion.vision.detector import FaceDetector
    from companion.vision.matching import best_match
    from companion.vision.preview import VisionPreview, draw_faces, to_image
    from companion.vision.recognizer import FaceRecognizer, KnownFaces

    known = KnownFaces(config.faces_dir).load()
    if not known:
        print("July doesn't know anyone yet: everyone will be a stranger. Run `enrol` first.")
    else:
        print("Knows: " + ", ".join(known))
    detector = FaceDetector(model_path(config.models_dir, YUNET), config.detect_score)
    recognizer = FaceRecognizer(model_path(config.models_dir, SFACE))
    camera = make_camera(config)
    if camera is None:
        raise SystemExit("No camera to look through.")
    preview = VisionPreview(camera.width, camera.height, config.window_scale)
    last = None
    try:
        while preview.open:
            frame = camera.read()
            if frame is None:
                time.sleep(0.05)
                continue
            faces = detector.find(frame)
            labels = []
            for face in faces:
                name, similarity = best_match(recognizer.embed(frame, face), known,
                                              config.match_threshold)
                labels.append(f"{name or 'stranger'} {similarity:.2f}")
            draw_faces((image := to_image(frame)), faces, labels)
            preview.show(image)
            names = [label.split()[0] for label in labels]
            if names != last:  # print only when who's there changes, not every frame
                print(", ".join(labels) or "no faces")
                last = names
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        preview.close()
        camera.close()


FOLLOW_DEADBAND = 0.1  # a face this close to the middle (-1..1) counts as centred: no move


async def follow(app_config, simulate_pan: bool) -> None:
    """Camera + face finder + head, no voice. On a fixed webcam (simulate_pan) the picture is a
    window that slides with the head's pan, so the head can 'bring you to the middle' like the
    real robot, whose camera turns with it."""
    import asyncio

    from companion.events import EventBus, LookAt, State, StateChanged
    from companion.head.runtime import HeadRuntime
    from companion.vision.detector import FaceDetector
    from companion.vision.geometry import pan_window, to_look_at, unlean
    from companion.vision.preview import VisionPreview, draw_faces, to_image

    config = app_config.vision
    detector = FaceDetector(model_path(config.models_dir, YUNET), config.detect_score)
    camera = make_camera(config)
    if camera is None:
        raise SystemExit("No camera to look through.")
    bus = EventBus()
    head = HeadRuntime.start(app_config, bus)
    if head is None:
        camera.close()
        raise SystemExit("No head (head.driver resolves to none).")
    bus.publish(StateChanged(State.IDLE))
    keep = 0.6
    fov = (config.fov_deg[0] * keep, config.fov_deg[1]) if simulate_pan else config.fov_deg
    roll = app_config.head.tilt_mode == "roll"
    width = int(camera.width * keep) if simulate_pan else camera.width
    preview = VisionPreview(width, camera.height, config.window_scale, title="July follows")

    def look() -> tuple:
        frame = camera.read()
        if frame is None:
            return None, []
        pan, tilt = head.head.position
        if simulate_pan:
            frame = pan_window(frame, pan, config.fov_deg[0], keep)
        elif roll and config.lean_correction:
            frame = unlean(frame, tilt * config.lean_correction)
        return frame, detector.find(frame)

    print("Move about in front of the camera. Close a window or Ctrl+C to stop.")
    try:
        while preview.open:
            frame, faces = await asyncio.to_thread(look)
            if frame is not None:
                if faces:
                    h, w = frame.shape[:2]
                    x, y = to_look_at(*faces[0].centre, w, h)
                    if abs(x) > FOLLOW_DEADBAND or abs(y) > FOLLOW_DEADBAND:
                        bus.publish(LookAt(x, y, fov))
                image = to_image(frame)
                draw_faces(image, faces)
                preview.show(image)
            await asyncio.sleep(1 / config.fps)
    finally:
        preview.close()
        await head.close()
        camera.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["models", "test", "detect", "enrol", "recognise",
                                            "faces", "forget", "follow"])
    parser.add_argument("name", nargs="?", help="who, for enrol and forget")
    parser.add_argument("--driver", choices=["auto", "picamera2", "webcam", "files"])
    parser.add_argument("--path", type=Path, help="pictures folder or video file for --driver files")
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    config = load_config(args.config).vision
    if args.command == "models":
        download(config.models_dir)
        return
    if args.command in ("faces", "forget"):
        from companion.vision.recognizer import KnownFaces

        known = KnownFaces(config.faces_dir)
        if args.command == "faces":
            print(", ".join(known.load()) or "Nobody yet.")
        elif not args.name:
            raise SystemExit("forget who? e.g. forget claude")
        else:
            print(f"Forgot {args.name}." if known.forget(args.name) else f"Didn't know {args.name}.")
        return

    changes = {"enabled": True}
    if args.driver:
        changes["driver"] = args.driver
    if args.path and args.command != "enrol":  # enrol reads a photo folder itself
        changes["files_path"] = args.path
        changes.setdefault("driver", "files")
    config = config.model_copy(update=changes)

    if args.command == "enrol":
        if not args.name:
            raise SystemExit("enrol who? e.g. enrol claude")
        run_enrol(config, args.name, args.path)
        return
    if args.command == "recognise":
        run_recognise(config)
        return
    if args.command == "follow":
        import asyncio

        from companion.vision.factory import has_picamera2

        app_config = load_config(args.config)
        app_config = app_config.model_copy(update={"vision": config})
        # A fixed camera (PC) can't turn with the head, so pretend it does
        simulate = config.driver in ("webcam", "files") or (config.driver == "auto" and not has_picamera2())
        try:
            asyncio.run(follow(app_config, simulate))
        except KeyboardInterrupt:
            pass
        return

    detector = None
    if args.command == "detect":
        from companion.vision.detector import FaceDetector

        detector = FaceDetector(model_path(config.models_dir, YUNET), config.detect_score)

    camera = make_camera(config)
    if camera is None:
        raise SystemExit("No camera to look through.")
    try:
        run_loop(camera, config.window_scale, detector)
    finally:
        camera.close()


if __name__ == "__main__":
    main()
