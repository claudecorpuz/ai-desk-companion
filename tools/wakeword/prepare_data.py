"""Download and convert the background audio openWakeWord mixes into training clips.

Usage: python prepare_data.py <data_dir>

Makes three folders of 16 kHz mono 16-bit WAV files (each skipped if already done):
  mit_rirs/      room impulse responses: make clean clips sound like they were said in a real room
  audioset_16k/  ~2,000 AudioSet clips of everyday sounds (4 parquet shards): background noise
  fma/           1 hour of music from the Free Music Archive: background music

Same sources as openWakeWord's training notebook. We decode audio ourselves with soundfile and
resample with scipy, instead of letting `datasets` do it, so there are fewer moving parts.
"""

from __future__ import annotations

import io
import sys
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.io import wavfile
from scipy.signal import resample_poly
from tqdm import tqdm

RATE = 16000
# Progress markers live in data/markers/, never inside the audio folders: openWakeWord uses
# every file in those folders as audio, and a stray marker file crashes training.
MARKERS = "markers"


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


def marker(folder: Path, name: str = "done") -> Path:
    """data/markers/<folder>.<name>, e.g. data/markers/mit_rirs.done"""
    path = folder.parent / MARKERS / f"{folder.name}.{name}"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def tidy(folder: Path) -> None:
    """Move markers that older versions of this script left inside the audio folder."""
    if not folder.is_dir():
        return
    for old in folder.glob(".*"):
        if old.is_file():
            old.replace(marker(folder, old.name.lstrip(".")))


def mark_done(folder: Path, count: int) -> None:
    marker(folder).write_text(str(count))


def is_done(folder: Path) -> bool:
    tidy(folder)
    if marker(folder).exists():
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
    mark_done(out, n)


def audioset(out: Path, work: Path, shards: int = 4) -> None:
    """Everyday sounds from AudioSet's balanced set: ~490 ten-second clips per parquet shard (~0.7 GB each).

    The repo used to hold .tar files of .flac clips; it now holds parquet files with the audio bytes
    inside. Each shard is downloaded, converted and deleted in turn, so a rerun resumes per shard.
    """
    if is_done(out):
        return
    import pyarrow.parquet as pq
    from huggingface_hub import hf_hub_download

    n = 0
    for i in range(shards):
        shard_done = marker(out, f"shard{i:02d}")
        if shard_done.exists():
            n += int(shard_done.read_text())
            continue
        name = f"data/bal_train/{i:02d}.parquet"
        path = hf_hub_download("agkphysics/AudioSet", name, repo_type="dataset", local_dir=work)
        k = 0
        table = pq.ParquetFile(path)
        with tqdm(total=table.metadata.num_rows, desc=f"AudioSet noise {i + 1}/{shards}") as bar:
            for batch in table.iter_batches(batch_size=32, columns=["video_id", "audio"]):
                for vid, audio in zip(batch.column("video_id").to_pylist(), batch.column("audio").to_pylist()):
                    k += save(out / f"{vid}.wav", audio_bytes(audio))
                    bar.update()
        shard_done.write_text(str(k))
        n += k
        Path(path).unlink()  # the WAVs are all we need
    mark_done(out, n)


def fma(out: Path, hours: float = 1.0) -> None:
    """Background music: the first hour of 30 s clips from the Free Music Archive's fma_small.zip.

    The zip is 7.7 GB, but a zip file has a table of contents at its end, so with HTTP range requests
    we read just that table and then only the clips we want (~60 MB), never the whole file.
    """
    if is_done(out):
        return
    import zipfile

    import fsspec

    want = int(hours * 3600 / 30)
    n = 0
    with fsspec.open("https://os.unil.cloud.switch.ch/fma/fma_small.zip", "rb", block_size=2**20) as f:
        with zipfile.ZipFile(f) as z:
            mp3s = [m for m in z.infolist() if m.filename.endswith(".mp3")]
            with tqdm(total=want, desc="FMA music") as bar:
                for m in mp3s:
                    if save(out / (Path(m.filename).stem + ".wav"), z.read(m)):
                        n += 1
                        bar.update()
                    if n >= want:
                        break
    mark_done(out, n)


def main() -> None:
    data = Path(sys.argv[1]).expanduser().resolve()
    mit_rirs(data / "mit_rirs")
    audioset(data / "audioset_16k", data / "downloads")
    fma(data / "fma")


if __name__ == "__main__":
    main()
