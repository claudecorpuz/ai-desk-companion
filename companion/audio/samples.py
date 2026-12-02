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


def tone(frequency: float, ms: int, sample_rate: int, volume: float = 0.3) -> np.ndarray:
    """A short beep as 16-bit samples, faded in and out so it doesn't click."""
    t = np.arange(sample_rate * ms // 1000) / sample_rate
    wave = np.sin(2 * np.pi * frequency * t) * volume
    fade = min(len(wave) // 4, sample_rate // 200)  # 5 ms
    if fade:
        ramp = np.linspace(0, 1, fade)
        wave[:fade] *= ramp
        wave[-fade:] *= ramp[::-1]
    return (wave * 32767).astype(np.int16)


def resample(samples: np.ndarray, from_rate: int, to_rate: int) -> np.ndarray:
    """Convert audio to another sample rate, e.g. Piper's 22050 Hz to a speaker's 48000 Hz."""
    if from_rate == to_rate:
        return samples
    from math import gcd

    from scipy.signal import resample_poly

    g = gcd(from_rate, to_rate)
    converted = resample_poly(samples.astype(np.float32), to_rate // g, from_rate // g)
    return np.clip(converted, -32768, 32767).astype(np.int16)
