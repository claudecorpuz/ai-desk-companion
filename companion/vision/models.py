"""The two face models July uses, from OpenCV's model zoo, and how to download them.

They're not in git (38 MB, and someone else's files): `python -m companion.vision models`
downloads them into vision.models_dir and checks each one's SHA-256, so a copy of July for
a friend gets exactly the same files.
"""
import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"


@dataclass(frozen=True)
class Model:
    file: str
    url: str
    sha256: str


YUNET = Model(  # finds faces: box, 5 landmarks (eyes, nose tip, mouth corners), score
    "face_detection_yunet_2023mar.onnx",
    ZOO + "face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4")
SFACE = Model(  # tells faces apart: turns a face into 128 numbers
    "face_recognition_sface_2021dec.onnx",
    ZOO + "face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79")
ALL = (YUNET, SFACE)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def model_path(models_dir: Path, model: Model) -> Path:
    path = Path(models_dir) / model.file
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: run `python -m companion.vision models`")
    return path


def download(models_dir: Path, report=print) -> None:
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    for model in ALL:
        path = models_dir / model.file
        if path.exists() and sha256_of(path) == model.sha256:
            report(f"{model.file}: already here, checksum OK")
            continue
        report(f"{model.file}: downloading...")
        part = path.with_suffix(".part")  # half a download never looks like a finished file
        urllib.request.urlretrieve(model.url, part)
        got = sha256_of(part)
        if got != model.sha256:
            part.unlink()
            raise ValueError(f"{model.file}: checksum is {got}, expected {model.sha256}")
        part.replace(path)
        report(f"{model.file}: done ({path.stat().st_size // 1024} KB), checksum OK")
