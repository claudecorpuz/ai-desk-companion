import asyncio
import sys
from contextlib import aclosing

import numpy as np

from companion.audio.sounddevice_audio import SoundDeviceAudioIn, SoundDeviceAudioOut
from companion.audio.wavfile import write_wav
from companion.config import load_config

SECONDS = 5


async def main() -> None:
    # Optional: a path to save the recording, e.g.
    #   python -m companion.audio data/test-audio/1-english.wav
    save_to = sys.argv[1] if len(sys.argv) > 1 else None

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

    if save_to:
        write_wav(save_to, recording, audio.sample_rate)
        print(f"Saved to {save_to}")
    print("Done.")


if __name__ == "__main__":
    asyncio.run(main())
