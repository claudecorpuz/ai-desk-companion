import asyncio
import sys
import time
from contextlib import aclosing
from pathlib import Path

from dotenv import load_dotenv

from companion.audio.file_audio import FileAudioIn
from companion.audio.samples import tone
from companion.audio.sounddevice_audio import SoundDeviceAudioIn, SoundDeviceAudioOut
from companion.audio.wavfile import read_wav
from companion.config import SttConfig, load_config
from companion.ears.base import SpeechToText, Transcript
from companion.ears.factory import make_stt
from companion.ears.openwakeword_wake import OpenWakeWord


def is_audio_path(arg: str) -> bool:
    return arg.lower().endswith(".wav") or Path(arg).is_dir()


def wav_files(paths: list[str]) -> list[Path]:
    """Expand folders into the .wav files inside them, sorted by name."""
    files: list[Path] = []
    for p in map(Path, paths):
        files.extend(sorted(p.glob("*.wav")) if p.is_dir() else [p])
    return files


def show(label: str, result: Transcript, live: bool) -> None:
    when = "after you stopped" if live else "to transcribe"
    said = result.text or "(nothing heard)"
    print(f"{label}[{result.language or '-'}, {result.seconds:.1f}s {when}, "
          f"{result.audio_seconds:.1f}s of audio] {said}")


async def files_once(stt: SpeechToText, files: list[Path]) -> None:
    """Send each whole file at once (the benchmark mode)."""
    for file in files:
        samples, rate = read_wav(file)
        show(f"{file.name}: ", await stt.transcribe(samples, rate), live=False)


async def files_live(stt: SpeechToText, files: list[Path], frame_ms: int) -> None:
    """Play each file through a pretend mic at real speed, so listen() streams it."""
    for file in files:
        samples, rate = read_wav(file)
        mic = FileAudioIn(samples, rate, frame_ms)
        async with aclosing(mic.frames()) as frames:
            show(f"{file.name}: ", await stt.listen(frames, rate), live=True)


async def from_mic(stt: SpeechToText, config) -> None:
    mic = SoundDeviceAudioIn(config.audio)
    while input("\nPress Enter, then talk; stop when you're done (q to quit): ").strip().lower() != "q":
        print("Listening...")
        async with aclosing(mic.frames()) as frames:
            show("", await stt.listen(frames, config.audio.sample_rate), live=True)


async def wake_loop(stt: SpeechToText, config) -> None:
    """Wait for the wake word, beep, stream what you say, repeat. Ctrl+C to stop."""
    print(f"Loading wake word '{config.wake.model}'...")
    wake = OpenWakeWord(config.wake)
    mic = SoundDeviceAudioIn(config.audio)
    speaker = SoundDeviceAudioOut(config.audio)
    rate = config.audio.sample_rate
    beep = tone(880, 120, rate)
    print("Ready. Say the wake word (Ctrl+C to stop).")
    # One mic stream for everything: the frames after the wake word go straight to listen()
    async with aclosing(mic.frames()) as frames:
        while True:
            score = await wake.wait(frames)
            print(f"Heard the wake word ({score:.2f}). Listening...")
            await speaker.play(beep, rate)
            show("", await stt.listen(frames, rate), live=True)
            print("Say the wake word again...")


async def main() -> None:
    # Usage:
    #   python -m companion.ears [azure | model] [language]                     talk into the mic
    #   python -m companion.ears [azure | model] [language] <folder or .wav>    transcribe saved files
    #   python -m companion.ears [azure | model] [language] live <folder>       stream files like a mic
    #   python -m companion.ears [azure | model] [language] wake                wake word, then listen
    load_dotenv()  # API keys from .env
    args = sys.argv[1:]
    live = "live" in args
    wake = "wake" in args
    words = [a for a in args if not is_audio_path(a) and a not in ("live", "wake")]
    paths = [a for a in args if is_audio_path(a)]

    config = load_config()
    stt_config = config.stt
    overrides = {}
    if words and words[0] == "azure":
        overrides["engine"] = "azure"
        words = [""] + words[1:]  # no model to choose for Azure
    elif words and words[0]:
        overrides["engine"] = "faster_whisper"  # naming a model means local Whisper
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

    if wake:
        await wake_loop(stt, config)
    elif paths and live:
        await files_live(stt, wav_files(paths), config.audio.frame_ms)
    elif paths:
        await files_once(stt, wav_files(paths))
    else:
        await from_mic(stt, config)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")  # Ctrl+C: exit quietly instead of a long traceback
