"""Try July's eyes (the camera, not the face).

  python -m companion.vision models   download the face models (YuNet, SFace) and check them
  python -m companion.vision test     show what the camera sees, with frames per second
  python -m companion.vision detect   the same, with boxes on the faces found and how long it took
  python -m companion.vision enrol claude          learn a face from the camera (10 shots)
  python -m companion.vision enrol claude --path data/faces-photos/claude   ... or from photos
  python -m companion.vision recognise             live: name and similarity on each face
  python -m companion.vision faces                 who July knows
  python -m companion.vision forget claude         delete a face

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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["models", "test", "detect", "enrol", "recognise",
                                            "faces", "forget"])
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
