import asyncio
import sys

from companion.audio.sounddevice_audio import SoundDeviceAudioOut
from companion.config import TtsConfig, load_config
from companion.mouth.piper_tts import PiperTextToSpeech


async def main() -> None:
    # Usage:
    #   python -m companion.mouth "Hello Claude"                       say it with the config voice
    #   python -m companion.mouth en_US-amy-medium "Hello Claude"      try another voice
    #   python -m companion.mouth                                      type lines, Enter to hear them
    args = sys.argv[1:]
    config = load_config()
    tts_config = config.tts
    if args and "-" in args[0] and "_" in args[0] and " " not in args[0]:
        tts_config = TtsConfig.model_validate({**tts_config.model_dump(), "voice": args[0]})
        args = args[1:]

    print(f"Loading voice '{tts_config.voice}'...")
    tts = PiperTextToSpeech(tts_config)
    speaker = SoundDeviceAudioOut(config.audio)

    async def say(text: str) -> None:
        speech = await tts.synthesize(text)
        print(f"  ({len(speech.samples) / speech.sample_rate:.1f}s of speech, "
              f"made in {speech.seconds:.2f}s at {speech.sample_rate} Hz)")
        await speaker.play(speech.samples, speech.sample_rate)

    if args:
        await say(" ".join(args))
        return
    while (line := input("\nType something for Inday to say (Enter on its own to quit): ").strip()):
        await say(line)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")
