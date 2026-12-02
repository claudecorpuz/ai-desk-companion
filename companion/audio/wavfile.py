import wave
from pathlib import Path

import numpy as np


def write_wav(path: str | Path, samples: np.ndarray, sample_rate: int) -> None:
    """Save mono 16-bit audio as a WAV file, creating the folder if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)  # 2 bytes = 16-bit
        f.setframerate(sample_rate)
        f.writeframes(samples.astype(np.int16).tobytes())


def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """Load a 16-bit WAV file as mono samples plus its sample rate.

    Stereo files are reduced to their first channel, like AudioIn does.
    """
    with wave.open(str(path), "rb") as f:
        if f.getsampwidth() != 2:
            raise ValueError(f"{path}: only 16-bit WAV files are supported")
        channels = f.getnchannels()
        sample_rate = f.getframerate()
        data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    return data.reshape(-1, channels)[:, 0].copy(), sample_rate
