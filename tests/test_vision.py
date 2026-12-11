from pathlib import Path

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from companion.config import VisionConfig
from companion.vision.camera import MemoryCamera, orient
from companion.vision.factory import OrientedCamera, make_camera
from companion.vision.files import FileCamera
from companion.vision.models import YUNET, sha256_of

MODELS = Path("data/models")
SAMPLE = Path("data/test-images/lena.jpg")  # OpenCV's sample photo (git-ignored)


def tiny(value: int, w: int = 4, h: int = 3) -> np.ndarray:
    return np.full((h, w, 3), value, dtype=np.uint8)


# --- cameras ---

def test_memory_camera_loops_and_stops():
    cam = MemoryCamera([tiny(1), tiny(2)])
    assert [cam.read()[0, 0, 0] for _ in range(3)] == [1, 2, 1]
    assert (cam.width, cam.height) == (4, 3)
    once = MemoryCamera([tiny(1)], loop=False)
    once.read()
    assert once.read() is None


def test_orient_turns_clockwise_and_flips():
    frame = np.arange(6, dtype=np.uint8).reshape(2, 3, 1).repeat(3, axis=2)  # [[0 1 2] [3 4 5]]
    turned = orient(frame, rotation=90)
    assert turned.shape[:2] == (3, 2)
    assert turned[0, :, 0].tolist() == [3, 0]           # the bottom-left comes round to the top-left
    assert orient(frame, hflip=True)[0, :, 0].tolist() == [2, 1, 0]
    assert orient(frame, vflip=True)[0, :, 0].tolist() == [3, 4, 5]


def test_oriented_camera_swaps_size_when_sideways():
    cam = OrientedCamera(MemoryCamera([tiny(1, w=4, h=3)]), rotation=270)
    assert (cam.width, cam.height) == (3, 4)
    assert cam.read().shape[:2] == (4, 3)


def test_file_camera_plays_a_folder_and_shrinks_big_photos(tmp_path):
    cv2.imwrite(str(tmp_path / "a.png"), tiny(10, w=1280, h=960))
    cv2.imwrite(str(tmp_path / "b.png"), tiny(20, w=100, h=100))
    (tmp_path / "notes.txt").write_text("not a picture")
    now = [0.0]
    cam = FileCamera(tmp_path, width=640, height=480, seconds_per_picture=2, clock=lambda: now[0])
    first = cam.read()
    assert first.shape[:2] == (480, 640) and first[0, 0, 0] == 10
    now[0] = 2.5
    assert cam.read()[0, 0, 0] == 20
    now[0] = 4.5
    assert cam.read()[0, 0, 0] == 10  # round again


def test_file_camera_complains_about_an_empty_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        FileCamera(tmp_path)


def test_make_camera_respects_the_privacy_switch_and_none():
    assert make_camera(VisionConfig(enabled=False), report=lambda _: None) is None
    assert make_camera(VisionConfig(driver="none"), report=lambda _: None) is None


def test_make_camera_auto_falls_back_to_files(tmp_path, monkeypatch):
    cv2.imwrite(str(tmp_path / "a.png"), tiny(5))
    import companion.vision.factory as factory

    monkeypatch.setattr(factory, "has_picamera2", lambda: False)
    monkeypatch.setattr(factory, "_open", lambda driver, cfg: (
        (_ for _ in ()).throw(OSError("no webcam")) if driver == "webcam"
        else FileCamera(cfg.files_path)))
    said = []
    cam = make_camera(VisionConfig(files_path=tmp_path), report=said.append)
    assert cam is not None and cam.read()[0, 0, 0] == 5
    assert any("webcam" in s for s in said) and any("using files" in s for s in said)


def test_make_camera_gives_up_quietly_with_nothing(tmp_path):
    said = []
    cam = make_camera(VisionConfig(driver="files", files_path=tmp_path / "missing"),
                      report=said.append)
    assert cam is None and "without vision" in said[-1]


def test_vision_config_checks_values():
    with pytest.raises(ValidationError):
        VisionConfig(rotation=45)
    with pytest.raises(ValidationError):
        VisionConfig(detect_score=1.5)


# --- face finding (needs the downloaded model; `python -m companion.vision models`) ---

needs_yunet = pytest.mark.skipif(not (MODELS / YUNET.file).exists(),
                                 reason="YuNet not downloaded")


@needs_yunet
def test_yunet_file_is_the_expected_one():
    assert sha256_of(MODELS / YUNET.file) == YUNET.sha256


@needs_yunet
def test_detector_finds_nothing_in_a_blank_picture():
    from companion.vision.detector import FaceDetector

    assert FaceDetector(MODELS / YUNET.file).find(tiny(128, w=320, h=240)) == []


@needs_yunet
@pytest.mark.skipif(not SAMPLE.exists(), reason="sample photo not downloaded")
def test_detector_finds_the_face_in_the_sample_photo():
    from companion.vision.detector import FaceDetector

    detector = FaceDetector(MODELS / YUNET.file)
    photo = cv2.imread(str(SAMPLE))
    faces = detector.find(photo)
    assert len(faces) == 1 and faces[0].score > 0.8
    cx, cy = faces[0].centre
    assert 200 < cx < 330 and 200 < cy < 330  # her face is near the middle of the 512x512 photo
    assert len(faces[0].landmarks) == 5
    # a different picture size straight after must still work (YuNet is told the new size)
    assert len(detector.find(cv2.resize(photo, (256, 256)))) == 1
