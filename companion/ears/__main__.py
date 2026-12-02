import asyncio
import sys
import time
from contextlib import aclosing
from pathlib import Path

import numpy as np
from dotenv import load_dotenv

from companion.audio.sounddevice_audio import SoundDeviceAudioIn
from companion.audio.wavfile import read_wav
from companion.config import SttConfig, load_config
from companion.ears.base import SpeechToText
from companion.ears.factory import make_stt

SECONDS = 5


def is_audio_path(arg: str) -> bool:
    return arg.lower().endswith(".wav") or Path(arg).is_dir()


def wav_files(paths: list[str]) -> list[Path]:
    """Expand folders into the .wav files inside them, sorted by name."""
    files: list[Path] = []
    for p in map(Path, paths):
        files.extend(sorted(p.glob("*.wav")) if p.is_dir() else [p])
    return files


async def record(mic: SoundDeviceAudioIn, frame_ms: int) -> np.ndarray:
    frames_needed = SECONDS * 1000 // frame_ms
    chunks: list[np.ndarray] = []
    async with aclosing(mic.frames()) as frames:
        async for frame in frames:
            chunks.append(frame)
            if len(chunks) >= frames_needed:
                break
    return np.concatenate(chunks)


async def transcribe_files(stt: SpeechToText, files: list[Path]) -> None:
    for file in files:
        samples, sample_rate = read_wav(file)
        result = await stt.transcribe(samples, sample_rate)
        print(f"{file.name}: [{result.language}, {result.seconds:.1f}s] {result.text}")


async def main() -> None:
    # Usage:
    #   python -m companion.ears [model] [language]                   talk into the mic
    #   python -m companion.ears [model] [language] <folder or .wav>  transcribe saved files
    #   python -m companion.ears azure [language] ...                 use Azure Speech instead
    load_dotenv()  # API keys from .env
    args = sys.argv[1:]
    words = [a for a in args if not is_audio_path(a)]
    paths = [a for a in args if is_audio_path(a)]

    config = load_config()
    stt_config = config.stt
    overrides = {}
    if words and words[0] == "azure":
        overrides["engine"] = "azure"
        words = [""] + words[1:]  # no model to choose for Azure
    if len(words) > 0 and words[0]:
        overrides["model"] = words[0]
    if len(words) > 1:
        overrides["language"] = words[1]
    if overrides:
        stt_config = SttConfig.model_validate({**stt_config.model_dump(), **overrides})

    name = "Azure Speech" if stt_config.engine == "azure" else f"Whisper '{stt_config.model}'"
    print(f"Loading {name} (language: {stt_config.language})...")
    start = time.perf_counter()
    stt = make_stt(stt_config)
    print(f"Loaded in {time.perf_counter() - start:.1f}s")

    if paths:
        await transcribe_files(stt, wav_files(paths))
        return

    mic = SoundDeviceAudioIn(config.audio)
    while input(f"\nPress Enter, then talk for {SECONDS}s (q to quit): ").strip().lower() != "q":
        samples = await record(mic, config.audio.frame_ms)
        result = await stt.transcribe(samples, config.audio.sample_rate)
        print(f"[{result.language}, {result.seconds:.1f}s] {result.text}")


if __name__ == "__main__":
    asyncio.run(main())
