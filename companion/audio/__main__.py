import asyncio
from contextlib import aclosing

import numpy as np

from companion.audio.sounddevice_audio import SoundDeviceAudioIn, SoundDeviceAudioOut
from companion.config import load_config

SECONDS = 3


async def main() -> None:
    audio = load_config().audio
    mic = SoundDeviceAudioIn(audio)
    speaker = SoundDeviceAudioOut(audio)

    frames_needed = SECONDS * 1000 // audio.frame_ms
    chunks: list[np.ndarray] = []

    print(f"Recording {SECONDS} seconds... talk now")
    async with aclosing(mic.frames()) as frames:
        async for frame in frames:
            chunks.append(frame)
            if len(chunks) >= frames_needed:
                break

    recording = np.concatenate(chunks)
    peak = int(np.abs(recording.astype(np.int32)).max())
    print(f"Got {len(recording)} samples, loudest {peak} of 32767. Playing back...")
    await speaker.play(recording, audio.sample_rate)
    print("Done.")


if __name__ == "__main__":
    asyncio.run(main())