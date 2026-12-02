import asyncio
import sys
import time
from contextlib import aclosing

import numpy as np

from companion.audio.sounddevice_audio import SoundDeviceAudioIn
from companion.config import SttConfig, load_config
from companion.ears.whisper_stt import WhisperSpeechToText

SECONDS = 5


async def record(mic: SoundDeviceAudioIn, frame_ms: int) -> np.ndarray:
    frames_needed = SECONDS * 1000 // frame_ms
    chunks: list[np.ndarray] = []
    async with aclosing(mic.frames()) as frames:
        async for frame in frames:
            chunks.append(frame)
            if len(chunks) >= frames_needed:
                break
    return np.concatenate(chunks)


async def main() -> None:
    config = load_config()
    stt_config = config.stt
    if len(sys.argv) > 1:
        # Try another model without editing config: python -m companion.ears small
        stt_config = SttConfig.model_validate({**stt_config.model_dump(), "model": sys.argv[1]})

    print(f"Loading Whisper '{stt_config.model}'...")
    start = time.perf_counter()
    stt = WhisperSpeechToText(stt_config)
    print(f"Loaded in {time.perf_counter() - start:.1f}s")

    mic = SoundDeviceAudioIn(config.audio)
    while input(f"\nPress Enter, then talk for {SECONDS}s (q to quit): ").strip().lower() != "q":
        samples = await record(mic, config.audio.frame_ms)
        result = await stt.transcribe(samples, config.audio.sample_rate)
        print(f"[{result.language}, {result.seconds:.1f}s] {result.text}")


if __name__ == "__main__":
    asyncio.run(main())