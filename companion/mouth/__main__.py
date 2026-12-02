import asyncio
import sys

from dotenv import load_dotenv

from companion.audio.sounddevice_audio import SoundDeviceAudioOut
from companion.config import load_config
from companion.mouth.factory import make_tts


async def main() -> None:
    # Usage:
    #   python -m companion.mouth "Hello Claude"            English route (en)
    #   python -m companion.mouth tl "Kumusta ka?"          Tagalog route
    #   python -m companion.mouth taglish "Uy, tapos na?"   Taglish route
    #   python -m companion.mouth                           type lines; start with tl: or taglish:
    load_dotenv()
    config = load_config()
    args = sys.argv[1:]
    lang = "en"
    if args and args[0] in config.tts.routes:
        lang, args = args[0], args[1:]

    print(f"Loading voices {sorted(set(config.tts.routes.values()))}...")
    tts = make_tts(config.tts)
    speaker = SoundDeviceAudioOut(config.audio)

    async def say(text: str, lang: str) -> None:
        speech = await tts.synthesize(text, lang)
        seconds = len(speech.samples) / speech.sample_rate
        print(f"  [{lang} -> {config.tts.routes.get(lang)}] {seconds:.1f}s of speech, "
              f"made in {speech.seconds:.2f}s at {speech.sample_rate} Hz")
        await speaker.play(speech.samples, speech.sample_rate)

    if args:
        await say(" ".join(args), lang)
        return
    while line := input("Type a line (start with tl: or taglish:, Enter alone quits): ").strip():
        prefix, colon, rest = line.partition(":")
        if colon and prefix in config.tts.routes:
            await say(rest.strip(), prefix)
        else:
            await say(line, "en")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")
