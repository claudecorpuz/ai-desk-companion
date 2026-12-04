"""Measure how well the wake word works: misses and false wakes (Phase 2 step 8d).

Record once, score as often as you like:
    python -m companion.ears.wake_test record yes 20     say the wake word 20 times
    python -m companion.ears.wake_test record no 10      10 minutes of talk/TV/room that must NOT wake it
    python -m companion.ears.wake_test record yes 50 --train   clips for TRAINING (tools/wakeword),
                                                         kept apart from the test clips
    python -m companion.ears.wake_test score             score with wake.model from config.yaml
    python -m companion.ears.wake_test score hey_jarvis  ...or with another model, to compare

Clips go to data/wake-test/ (training clips: data/wake-train/). Both are git-ignored: they're
recordings of your voice. Never train on the test clips, or the test can't tell you anything.
"""
import asyncio
import sys
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from companion.audio.samples import frame_samples
from companion.audio.sounddevice_audio import SoundDeviceAudioIn
from companion.audio.wavfile import read_wav, write_wav
from companion.config import WakeConfig, load_config

FOLDER = Path("data/wake-test")
TRAIN_FOLDER = Path("data/wake-train")
YES_CLIP_SECONDS = 3     # long enough to press Enter, take a breath and say it
NO_CHUNK_SECONDS = 60    # "no" audio is saved a minute per file, so Ctrl+C loses little
COOLDOWN_MS = 2000       # after a wake, ignore 2 s: one long "heyyy July" counts once
THRESHOLDS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
MAX_MISS_RATE = 0.05     # openWakeWord's suggested targets
MAX_FALSE_PER_HOUR = 0.5


# ---------- The maths (pure functions: no mic, no model, easy to unit test) ----------

def count_wakes(scores: list[float], threshold: float, frame_ms: int,
                cooldown_ms: int = COOLDOWN_MS) -> int:
    """How many times these frame scores would have woken July."""
    wakes = 0
    skip_until = -1
    cooldown_frames = cooldown_ms // frame_ms
    for i, score in enumerate(scores):
        if i >= skip_until and score >= threshold:
            wakes += 1
            skip_until = i + cooldown_frames  # the live app is busy listening after a wake
    return wakes


def miss_rate(peaks: list[float], threshold: float) -> float:
    """Share of "yes" clips whose best score never reached the threshold."""
    return sum(peak < threshold for peak in peaks) / len(peaks)


@dataclass
class Row:
    threshold: float
    miss_rate: float
    false_per_hour: float

    @property
    def meets_targets(self) -> bool:
        return self.miss_rate <= MAX_MISS_RATE and self.false_per_hour <= MAX_FALSE_PER_HOUR


def build_table(yes_peaks: list[float], no_scores: list[list[float]], no_seconds: float,
                frame_ms: int, thresholds: list[float] = THRESHOLDS) -> list[Row]:
    """One row per threshold: misses on the yes clips, false wakes per hour on the no audio."""
    hours = no_seconds / 3600
    return [
        Row(
            threshold=t,
            miss_rate=miss_rate(yes_peaks, t),
            false_per_hour=sum(count_wakes(s, t, frame_ms) for s in no_scores) / hours,
        )
        for t in thresholds
    ]


def suggest(rows: list[Row]) -> Row | None:
    """The lowest threshold that meets both targets: as few misses as possible
    while staying quiet enough. None if no threshold meets both."""
    passing = [row for row in rows if row.meets_targets]
    return min(passing, key=lambda row: row.threshold) if passing else None


# ---------- Recording ----------

async def record_seconds(mic: SoundDeviceAudioIn, seconds: float, sample_rate: int) -> np.ndarray:
    wanted = int(seconds * sample_rate)
    chunks: list[np.ndarray] = []
    async with aclosing(mic.frames()) as frames:
        async for frame in frames:
            chunks.append(frame)
            if sum(len(c) for c in chunks) >= wanted:
                break
    return np.concatenate(chunks)[:wanted]


def next_number(folder: Path) -> int:
    """Carry on numbering after any clips already there, so a second session adds to the first."""
    numbers = [int(p.stem) for p in folder.glob("*.wav") if p.stem.isdigit()]
    return max(numbers, default=0) + 1


def yes_folder(train: bool) -> Path:
    return TRAIN_FOLDER if train else FOLDER / "yes"


async def record_yes(count: int, train: bool = False) -> None:
    audio = load_config().audio
    mic = SoundDeviceAudioIn(audio)
    folder = yes_folder(train)
    first = next_number(folder)
    print(f"Saving to {folder}. Say only the wake word in each clip.")
    print("Mix it up: near and far, quiet and normal, quick and slow, facing it and turned away.")
    for n in range(first, first + count):
        if input(f"\n[{n - first + 1}/{count}] Press Enter, then say the wake word "
                 f"(q to stop): ").strip().lower() == "q":
            break
        samples = await record_seconds(mic, YES_CLIP_SECONDS, audio.sample_rate)
        write_wav(folder / f"{n:03d}.wav", samples, audio.sample_rate)
        print(f"  saved {n:03d}.wav")


async def record_no(minutes: float) -> None:
    audio = load_config().audio
    mic = SoundDeviceAudioIn(audio)
    folder = FOLDER / "no"
    n = next_number(folder)
    chunks = max(1, round(minutes * 60 / NO_CHUNK_SECONDS))
    print(f"Recording {chunks} minute(s). Talk normally, play TV/YouTube, let the room be itself.")
    print("Don't say the wake word. Ctrl+C stops early (finished minutes are kept).")
    for i in range(chunks):
        samples = await record_seconds(mic, NO_CHUNK_SECONDS, audio.sample_rate)
        write_wav(folder / f"{n + i:03d}.wav", samples, audio.sample_rate)
        print(f"  minute {i + 1}/{chunks} saved")


# ---------- Scoring ----------

def load_clips(folder: Path, sample_rate: int) -> list[tuple[Path, np.ndarray]]:
    clips = []
    for path in sorted(folder.glob("*.wav")):
        samples, rate = read_wav(path)
        if rate != sample_rate:
            raise ValueError(f"{path} is {rate} Hz; the wake word needs {sample_rate} Hz")
        clips.append((path, samples))
    return clips


def score(model: str | None) -> None:
    # Imported here so recording works even where openWakeWord isn't installed
    from companion.ears.openwakeword_wake import OpenWakeWord

    config = load_config()
    wake_config = WakeConfig(model=model) if model else config.wake
    rate, frame_ms = config.audio.sample_rate, config.audio.frame_ms
    frame_size = frame_samples(rate, frame_ms)
    yes = load_clips(FOLDER / "yes", rate)
    no = load_clips(FOLDER / "no", rate)
    if not yes or not no:
        print(f"Need clips in both {FOLDER / 'yes'} and {FOLDER / 'no'}: record them first.")
        return

    print(f"Model: {wake_config.model}")
    wake = OpenWakeWord(wake_config)

    print(f"\n{len(yes)} 'yes' clips (best score in each):")
    peaks = []
    for path, samples in yes:
        peak = max(wake.frame_scores(samples, frame_size), default=0.0)
        peaks.append(peak)
        print(f"  {path.name}  {peak:.2f}  {'#' * round(peak * 20)}")

    no_scores = [wake.frame_scores(samples, frame_size) for _, samples in no]
    no_seconds = sum(len(samples) for _, samples in no) / rate
    rows = build_table(peaks, no_scores, no_seconds, frame_ms)

    print(f"\n{no_seconds / 60:.0f} minutes of 'no' audio. Targets: misses <= "
          f"{MAX_MISS_RATE:.0%}, false wakes <= {MAX_FALSE_PER_HOUR}/hour")
    print("  threshold   misses   false wakes/hour")
    for row in rows:
        mark = "  <- meets both" if row.meets_targets else ""
        print(f"     {row.threshold:.1f}      {row.miss_rate:5.0%}      {row.false_per_hour:6.1f}{mark}")

    best = suggest(rows)
    if best:
        print(f"\nSuggested wake.threshold: {best.threshold}  (now {config.wake.threshold})")
    else:
        print("\nNo threshold meets both targets: see which side fails (misses or false wakes).")
    one_wake = 3600 / no_seconds
    print(f"Note: with {no_seconds / 60:.0f} minutes of 'no' audio, a single false wake "
          f"already counts as {one_wake:.1f}/hour. Record more to measure finer.")


def main() -> None:
    args = sys.argv[1:]
    train = "--train" in args
    args = [a for a in args if a != "--train"]
    if len(args) == 3 and args[0] == "record" and args[1] == "yes":
        asyncio.run(record_yes(int(args[2]), train))
    elif len(args) == 3 and args[0] == "record" and args[1] == "no":
        asyncio.run(record_no(float(args[2])))
    elif args and args[0] == "score":
        score(args[1] if len(args) > 1 else None)
    else:
        print(__doc__)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
