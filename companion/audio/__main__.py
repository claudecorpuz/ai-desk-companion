import asyncio
import sys
from contextlib import aclosing

import numpy as np

from companion.audio.sounddevice_audio import SoundDeviceAudioIn, SoundDeviceAudioOut
from companion.audio.wavfile import write_wav
from companion.config import load_config
from companion.ears.endpoint import loudness

SECONDS = 5


async def measure(mic: SoundDeviceAudioIn, frame_ms: int, seconds: int) -> list[float]:
    """Loudness of each frame for a few seconds."""
    levels: list[float] = []
    async with aclosing(mic.frames()) as frames:
        async for frame in frames:
            levels.append(loudness(frame))
            if len(levels) >= seconds * 1000 // frame_ms:
                break
    return levels


async def levels() -> None:
    """Measure the room, then your voice, and suggest a silence_threshold."""
    audio = load_config().audio
    mic = SoundDeviceAudioIn(audio)
    input("Stay QUIET (normal room, fan running), press Enter, wait 3 s...")
    quiet = await measure(mic, audio.frame_ms, 3)
    input("Now press Enter and TALK normally for 3 s...")
    talk = await measure(mic, audio.frame_ms, 3)
    noise, voice = max(quiet), float(np.median(talk))
    print(f"Quiet room: typical {np.median(quiet):.0f}, loudest {noise:.0f}")
    print(f"Talking:    typical {voice:.0f}, loudest {max(talk):.0f}")
    if voice > noise * 2:
        print(f"Suggested stt.silence_threshold: {int((noise + voice) / 2)}")
    else:
        print("Your voice is barely louder than the room: move closer or reduce the noise.")


async def main() -> None:
    # Optional:
    #   python -m companion.audio data/test-audio/1-english.wav   record and save
    #   python -m companion.audio levels                          measure room and voice
    if len(sys.argv) > 1 and sys.argv[1] == "levels":
        await levels()
        return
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
