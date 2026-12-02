import asyncio
import sys
from contextlib import aclosing

import numpy as np

from companion.audio.sounddevice_audio import SoundDeviceAudioIn, SoundDeviceAudioOut
from companion.audio.wavfile import write_wav
from companion.config import load_config
from companion.ears.endpoint import loudness

SECONDS = 5


async def measure(mic: SoundDeviceAudioIn, frame_ms: int, seconds: float) -> list[float]:
    """Loudness of each frame for a few seconds, skipping the first half-second
    (the click of the Enter key you just pressed)."""
    skip = 500 // frame_ms
    levels: list[float] = []
    async with aclosing(mic.frames()) as frames:
        async for frame in frames:
            levels.append(loudness(frame))
            if len(levels) >= skip + seconds * 1000 // frame_ms:
                break
    return levels[skip:]


async def levels() -> None:
    """Measure the room, then your voice, and suggest a silence_threshold."""
    audio = load_config().audio
    mic = SoundDeviceAudioIn(audio)
    input("Press Enter, then stay QUIET for 3 s (room as normal, fan running)...")
    quiet = await measure(mic, audio.frame_ms, 3)
    input("Press Enter, then TALK normally for 3 s...")
    talk = await measure(mic, audio.frame_ms, 3)

    # Room: what 90% of quiet frames stay under (ignores rare clicks)
    # Voice: your louder quarter of frames (the words, not the gaps between them)
    noise = float(np.percentile(quiet, 90))
    voice = float(np.percentile(talk, 75))
    print(f"Room noise: {noise:.0f}   (quietest {min(quiet):.0f}, loudest {max(quiet):.0f})")
    print(f"Your voice: {voice:.0f}   (loudest {max(talk):.0f})")
    if voice > noise * 3:
        # Halfway on a "times louder" scale, since hearing works in ratios
        print(f"Suggested stt.silence_threshold: {int((noise * voice) ** 0.5)}")
    else:
        print("Your voice is less than 3x louder than the room: move closer or reduce the noise.")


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
