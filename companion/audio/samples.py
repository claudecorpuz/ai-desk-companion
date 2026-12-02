import numpy as np


def frame_samples(sample_rate: int, frame_ms: int) -> int:
    """How many samples fit in one frame (16000 Hz x 80 ms = 1280)."""
    return sample_rate * frame_ms // 1000


def pick_channel(block: np.ndarray, channel: int) -> np.ndarray:
    """Take one channel from a (samples, channels) block as a 1-D array."""
    return block[:, channel].copy()


def apply_volume(samples: np.ndarray, volume: float) -> np.ndarray:
    """Scale 16-bit audio by volume (0.0 to 1.0) and keep it 16-bit."""
    scaled = samples.astype(np.float32) * volume
    return np.clip(scaled, -32768, 32767).astype(np.int16)


def to_channels(mono: np.ndarray, channels: int) -> np.ndarray:
    """Copy mono audio into every channel, e.g. for a 2-channel speaker."""
    return np.repeat(mono[:, np.newaxis], channels, axis=1)