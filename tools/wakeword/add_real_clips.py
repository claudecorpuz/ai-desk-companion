"""Mix real recordings of the wake word into the synthetic training clips.

Usage: python add_real_clips.py <wakeword.yaml> <repo dir> <positive_train dir>

Reads the clips recorded with `python -m companion.ears.wake_test record yes 50 --train`
(data/wake-train/ by default), trims the silence around the phrase, and writes `copies` copies of
each into positive_train/. The augment step then adds different noise and room echo to every copy,
so 50 clips x 30 copies become 1,500 different-sounding examples next to the synthetic ones.

The test clips (data/wake-test/) are never used here: training on them would make the test meaningless.
Old real_*.wav files are removed first, so rerunning never doubles them up.
"""

from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
import yaml

RATE = 16000
FRAME = 480            # 30 ms
MIN_SPEECH_FRAMES = 3  # a louder run shorter than 90 ms (a key click) isn't speech
MARGIN_S = 0.15        # silence kept before and after the phrase
LONG_S = 2.0           # longer than this after trimming: probably more than just the wake word


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != RATE or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise SystemExit(f"{path}: need 16 kHz mono 16-bit, the format wake_test records")
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def write_wav(path: Path, samples: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.astype(np.int16).tobytes())


def trim(samples: np.ndarray) -> np.ndarray:
    """Cut the silence before and after the speech, keeping a small margin."""
    n = len(samples) // FRAME
    if n == 0:
        return samples
    rms = np.sqrt((samples[: n * FRAME].astype(np.float32).reshape(n, FRAME) ** 2).mean(axis=1))
    loud = rms > max(4 * np.median(rms), 0.1 * rms.max())
    # Keep only runs of loud frames long enough to be speech
    runs, start = [], None
    for i, on in enumerate(list(loud) + [False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            if i - start >= MIN_SPEECH_FRAMES:
                runs.append((start, i))
            start = None
    if not runs:
        return samples
    margin = int(MARGIN_S * RATE)
    first = max(0, runs[0][0] * FRAME - margin)
    last = min(len(samples), runs[-1][1] * FRAME + margin)
    return samples[first:last]


def main() -> None:
    ours = yaml.safe_load(Path(sys.argv[1]).read_text())
    repo, dest = Path(sys.argv[2]), Path(sys.argv[3])
    real = ours.get("real_clips") or {}
    folder = repo / real.get("folder", "data/wake-train")
    copies = int(real.get("copies", 30))

    for old in dest.glob("real_*.wav"):
        old.unlink()
    clips = sorted(folder.glob("*.wav"))
    if not clips:
        print(f"No real clips in {folder}: training on synthetic clips only.")
        return
    dest.mkdir(parents=True, exist_ok=True)
    lengths, long = [], []
    for clip in clips:
        speech = trim(read_wav(clip))
        lengths.append(len(speech) / RATE)
        if len(speech) / RATE > LONG_S:
            long.append(clip.name)
        for k in range(copies):
            write_wav(dest / f"real_{clip.stem}_{k:02d}.wav", speech)
    print(f"Added {len(clips)} real clips x {copies} copies = {len(clips) * copies} to {dest} "
          f"(trimmed lengths {min(lengths):.2f}-{max(lengths):.2f} s)")
    if long:
        print(f"Check these: over {LONG_S} s after trimming, so maybe more than the wake word "
              f"(extra words, noise). Delete any that aren't just 'hey July': {', '.join(long)}")


if __name__ == "__main__":
    main()
