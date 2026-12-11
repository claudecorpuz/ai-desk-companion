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


# --- your exercise: companion/vision/matching.py (run with -k match) ---

from companion.vision.matching import best_match, cosine_similarity  # noqa: E402


def test_match_cosine_of_the_same_direction_is_one():
    a = np.array([1.0, 2.0, 3.0])
    assert cosine_similarity(a, a) == pytest.approx(1.0)
    assert cosine_similarity(a, a * 10) == pytest.approx(1.0)  # length doesn't matter


def test_match_cosine_of_right_angles_and_opposites():
    assert cosine_similarity(np.array([1.0, 0.0]), np.array([0.0, 5.0])) == pytest.approx(0.0)
    assert cosine_similarity(np.array([1.0, 2.0]), np.array([-1.0, -2.0])) == pytest.approx(-1.0)


def test_match_cosine_worked_example():
    # dot = 1*4 + 2*5 + 3*6 = 32; lengths sqrt(14) and sqrt(77); 32 / sqrt(14 * 77) = 0.9746
    assert cosine_similarity(np.array([1.0, 2.0, 3.0]), np.array([4.0, 5.0, 6.0])) == pytest.approx(0.9746, abs=1e-4)


def test_match_cosine_returns_a_plain_float_and_handles_zeros():
    result = cosine_similarity(np.ones(128, dtype=np.float32), np.ones(128, dtype=np.float32))
    assert type(result) is float
    assert cosine_similarity(np.zeros(3), np.array([1.0, 2.0, 3.0])) == 0.0


def test_match_best_match_picks_the_most_similar_person():
    known = {"claude": np.array([1.0, 0.0, 0.0]), "maria": np.array([0.0, 1.0, 0.0])}
    name, similarity = best_match(np.array([0.9, 0.1, 0.0]), known, threshold=0.5)
    assert name == "claude" and similarity == pytest.approx(0.9939, abs=1e-3)
    assert best_match(np.array([0.2, 0.9, 0.1]), known, threshold=0.5)[0] == "maria"


def test_match_best_match_says_stranger_below_the_threshold_but_reports_the_nearest():
    known = {"claude": np.array([1.0, 0.0]), "maria": np.array([0.0, 1.0])}
    name, similarity = best_match(np.array([1.0, 1.0]), known, threshold=0.9)  # 0.707 to both
    assert name is None and similarity == pytest.approx(0.7071, abs=1e-3)


def test_match_best_match_counts_exactly_the_threshold_as_a_match():
    known = {"claude": np.array([1.0, 0.0])}
    assert best_match(np.array([1.0, 0.0]), known, threshold=1.0)[0] == "claude"


def test_match_best_match_with_nobody_known():
    assert best_match(np.array([1.0, 2.0]), {}) == (None, 0.0)


# --- recognising (mine) ---

from companion.vision.detector import FoundFace  # noqa: E402
from companion.vision.enrol import good_shot  # noqa: E402
from companion.vision.models import SFACE  # noqa: E402
from companion.vision.recognizer import KnownFaces, average  # noqa: E402


def face(w: float, score: float = 0.95) -> FoundFace:
    return FoundFace(0, 0, w, w, score, ((0, 0),) * 5, np.zeros(15, dtype=np.float32))


def test_good_shot_wants_one_big_sure_face():
    assert good_shot([face(100)], 640) is not None
    assert good_shot([], 640) is None
    assert good_shot([face(100), face(90)], 640) is None   # two people would mix up
    assert good_shot([face(40)], 640) is None              # too small / far away
    assert good_shot([face(100, score=0.85)], 640) is None  # not sure enough


def test_average_counts_each_shot_equally():
    mean = average([np.array([10.0, 0.0]), np.array([0.0, 1.0])])  # lengths 10 and 1
    assert mean == pytest.approx([0.5, 0.5])                        # same weight after scaling


def test_known_faces_save_load_forget(tmp_path):
    faces = KnownFaces(tmp_path / "faces")
    assert faces.load() == {}
    faces.save("Claude", np.arange(4, dtype=np.float32))
    loaded = faces.load()
    assert list(loaded) == ["claude"] and loaded["claude"].tolist() == [0, 1, 2, 3]
    assert faces.forget("claude") and not faces.forget("claude")
    with pytest.raises(ValueError):
        faces.save("../evil", np.zeros(4))


needs_both = pytest.mark.skipif(
    not ((MODELS / YUNET.file).exists() and (MODELS / SFACE.file).exists() and SAMPLE.exists()),
    reason="models or sample photo not downloaded")


@needs_both
def test_sface_says_a_mirrored_photo_is_the_same_person():
    from companion.vision.detector import FaceDetector
    from companion.vision.recognizer import FaceRecognizer

    detector, recognizer = FaceDetector(MODELS / YUNET.file), FaceRecognizer(MODELS / SFACE.file)
    photo = cv2.imread(str(SAMPLE))
    a = recognizer.embed(photo, detector.find(photo)[0])
    mirrored = cv2.flip(photo, 1)
    b = recognizer.embed(mirrored, detector.find(mirrored)[0])
    assert a.shape == (128,)
    similarity = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))  # (the answer to your exercise!)
    assert similarity > 0.6


# --- step 4: pixels -> LookAt, and undoing the lean ---

from companion.vision.geometry import pan_window, to_look_at, unlean  # noqa: E402


@pytest.mark.parametrize("px, py, expected", [
    (320, 240, (0.0, 0.0)),     # middle
    (640, 240, (1.0, 0.0)),     # right edge = July's right
    (0, 240, (-1.0, 0.0)),      # left edge
    (320, 0, (0.0, 1.0)),       # top = up (picture y grows down)
    (480, 360, (0.5, -0.5)),    # right and below
    (700, -10, (1.0, 1.0)),     # outside the picture: clamped
])
def test_to_look_at(px, py, expected):
    assert to_look_at(px, py, 640, 480) == pytest.approx(expected)


def test_unlean_turns_the_picture_clockwise_for_a_lean_to_his_right():
    frame = np.zeros((101, 101, 3), dtype=np.uint8)
    frame[10, 50] = 255                       # a dot straight above the centre
    turned = unlean(frame, 90)                # lean right 90 -> turn the picture clockwise 90
    ys, xs = np.nonzero(turned[:, :, 0])
    assert abs(ys.mean() - 50) < 2 and xs.mean() > 85  # the dot is now right of centre
    assert unlean(frame, 0.2) is frame        # tiny leans aren't worth turning


def test_pan_window_slides_with_the_pan():
    frame = np.tile(np.arange(100, dtype=np.uint8), (10, 1))[:, :, None].repeat(3, axis=2)
    middle = pan_window(frame, 0, fov_deg=100, keep=0.6)
    assert middle.shape[1] == 60 and middle[0, 0, 0] == 20
    assert pan_window(frame, 10, fov_deg=100, keep=0.6)[0, 0, 0] == 30   # turned right: see further right
    assert pan_window(frame, 90, fov_deg=100, keep=0.6)[0, 0, 0] == 40   # stops at the edge


def test_head_turns_further_for_a_wider_camera():
    from companion.config import HeadConfig
    from companion.events import EventBus, LookAt
    from companion.head.controller import HeadController
    from companion.head.head import Head
    from companion.head.servos import MemoryServos

    def pan_asked_for(fov):
        bus = EventBus()
        head = Head(MemoryServos(), HeadConfig(), report=lambda _: None)
        asked = []
        head.look = lambda pan=None, tilt=None, speed_dps=None: asked.append(pan)
        HeadController(bus, head, HeadConfig())
        asked.clear()                      # ignore anything the controller did on start
        bus.publish(LookAt(1.0, 0.0, fov))  # face at the right edge
        return asked[-1]

    narrow, wide = pan_asked_for((40.0, 30.0)), pan_asked_for((80.0, 30.0))
    assert narrow == pytest.approx(10.0)   # half the view (20) x follow gain (0.5)
    assert wide == pytest.approx(2 * narrow)
