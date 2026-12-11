"""Try July's eyes (the camera, not the face).

  python -m companion.vision models   download the face models (YuNet, SFace) and check them
  python -m companion.vision test     show what the camera sees, with frames per second
  python -m companion.vision detect   the same, with boxes on the faces found and how long it took

Camera: the Pi camera, else a webcam, else the pictures in vision.files_path (vision.driver: auto).
--driver and --path override it, e.g. --driver files --path data/test-images
Close the window or press Ctrl+C to stop.
"""
import argparse
import time
from pathlib import Path

from companion.config import load_config
from companion.vision.factory import make_camera
from companion.vision.models import YUNET, download, model_path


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["models", "test", "detect"])
    parser.add_argument("--driver", choices=["auto", "picamera2", "webcam", "files"])
    parser.add_argument("--path", type=Path, help="pictures folder or video file for --driver files")
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    config = load_config(args.config).vision
    if args.command == "models":
        download(config.models_dir)
        return

    changes = {"enabled": True}
    if args.driver:
        changes["driver"] = args.driver
    if args.path:
        changes["files_path"] = args.path
        changes.setdefault("driver", "files")
    config = config.model_copy(update=changes)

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
