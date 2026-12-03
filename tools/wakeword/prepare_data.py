"""Download and convert the background audio openWakeWord mixes into training clips.

Usage: python prepare_data.py <data_dir>

Makes three folders of 16 kHz mono 16-bit WAV files (each skipped if already done):
  mit_rirs/      room impulse responses: make clean clips sound like they were said in a real room
  audioset_16k/  one AudioSet shard (~20k clips of everyday sounds): background noise
  fma/           1 hour of music from the Free Music Archive: background music

Same sources as openWakeWord's training notebook. We decode audio ourselves with soundfile and
resample with scipy, instead of letting `datasets` do it, so there are fewer moving parts.
"""

from __future__ import annotations

import io
import sys
import tarfile
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.io import wavfile
from scipy.signal import resample_poly
from tqdm import tqdm

RATE = 16000
DONE = ".done"  # marker file written when a folder is complete


def to_16k_int16(audio: np.ndarray, rate: int) -> np.ndarray:
    """Any rate, mono or stereo, float -> 16 kHz mono int16."""
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if rate != RATE:
        g = gcd(rate, RATE)
        audio = resample_poly(audio, RATE // g, rate // g)
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)


def audio_bytes(audio: dict) -> bytes:
    """A `datasets` audio cell with decode=False holds either the bytes or a path/URL to them."""
    if audio.get("bytes"):
        return audio["bytes"]
    import fsspec

    with fsspec.open(audio["path"], "rb") as f:
        return f.read()


def save(path: Path, data: bytes) -> bool:
    """Decode audio bytes and write a 16 kHz WAV. Returns False for files that can't be read."""
    try:
        audio, rate = sf.read(io.BytesIO(data), dtype="float32")
    except Exception:
        return False
    if audio.size == 0:
        return False
    wavfile.write(path, RATE, to_16k_int16(audio, rate))
    return True


def is_done(folder: Path) -> bool:
    if (folder / DONE).exists():
        print(f"have {folder.name}/ ({sum(1 for _ in folder.glob('*.wav'))} clips)")
        return True
    folder.mkdir(parents=True, exist_ok=True)
    return False


def mit_rirs(out: Path) -> None:
    if is_done(out):
        return
    import datasets

    ds = datasets.load_dataset("davidscripka/MIT_environmental_impulse_responses", split="train", streaming=True)
    ds = ds.cast_column("audio", datasets.Audio(decode=False))
    n = 0
    for i, row in enumerate(tqdm(ds, desc="MIT room echoes")):
        name = Path(row["audio"].get("path") or f"rir_{i}.wav").stem + ".wav"
        n += save(out / name, audio_bytes(row["audio"]))
    (out / DONE).write_text(str(n))


def audioset(out: Path, work: Path) -> None:
    if is_done(out):
        return
    from huggingface_hub import HfApi, hf_hub_download

    # The repo has moved files around before, so look the shard up instead of hard-coding its path.
    files = HfApi().list_repo_files("agkphysics/AudioSet", repo_type="dataset")
    shard = next((f for f in files if f.endswith("bal_train09.tar")), None)
    if shard is None:
        raise SystemExit("Couldn't find bal_train09.tar in agkphysics/AudioSet; tars there: "
                         + ", ".join(f for f in files if f.endswith(".tar"))[:500])
    tar_path = hf_hub_download("agkphysics/AudioSet", shard, repo_type="dataset", local_dir=work)
    n = 0
    with tarfile.open(tar_path) as tar:
        for member in tqdm(tar, desc="AudioSet noise"):
            if member.isfile() and member.name.endswith(".flac"):
                n += save(out / (Path(member.name).stem + ".wav"), tar.extractfile(member).read())
    (out / DONE).write_text(str(n))
    Path(tar_path).unlink()  # the WAVs are all we need


def fma(out: Path, hours: float = 1.0) -> None:
    if is_done(out):
        return
    import datasets

    ds = datasets.load_dataset("rudraml/fma", name="small", split="train", streaming=True)
    ds = ds.cast_column("audio", datasets.Audio(decode=False))
    want = int(hours * 3600 / 30)  # FMA small = 30 s clips
    n = 0
    with tqdm(total=want, desc="FMA music") as bar:
        for i, row in enumerate(ds):
            name = Path(row["audio"].get("path") or f"fma_{i}.mp3").stem + ".wav"
            if save(out / name, audio_bytes(row["audio"])):
                n += 1
                bar.update()
            if n >= want:
                break
    (out / DONE).write_text(str(n))


def main() -> None:
    data = Path(sys.argv[1]).expanduser().resolve()
    mit_rirs(data / "mit_rirs")
    audioset(data / "audioset_16k", data / "downloads")
    fma(data / "fma")


if __name__ == "__main__":
    main()
