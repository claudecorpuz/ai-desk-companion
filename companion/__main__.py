import asyncio

from dotenv import load_dotenv

from companion.audio.sounddevice_audio import SoundDeviceAudioIn, SoundDeviceAudioOut
from companion.brain.anthropic_brain import AnthropicBrain
from companion.config import load_config
from companion.ears.factory import make_stt
from companion.ears.openwakeword_wake import OpenWakeWord
from companion.events import (EventBus, Problem, ReplyDone, ReplySentence, StateChanged,
                              UserSaid, WakeHeard)
from companion.mouth.piper_tts import PiperTextToSpeech
from companion.orchestrator import Orchestrator


def console_log(bus: EventBus) -> None:
    """Print what's happening. The face and health page will subscribe the same way."""
    bus.subscribe(StateChanged, lambda e: print(f"  [{e.state.value}]"))
    bus.subscribe(WakeHeard, lambda e: print(f"Wake word ({e.score:.2f})"))
    bus.subscribe(UserSaid, lambda e: print(f"You ({e.via}): {e.text}"))
    bus.subscribe(ReplySentence, lambda e: print(f"Inday ({e.mood}, {e.lang}): {e.text}"))
    bus.subscribe(ReplyDone, lambda e: print("Inday ignored that.") if e.ignored else None)
    bus.subscribe(Problem, lambda e: print(f"[problem in {e.where}] {e.message}"))


async def main() -> None:
    load_dotenv()  # API keys from .env
    config = load_config()
    bus = EventBus()
    console_log(bus)

    print("Waking Inday up...")
    persona = config.persona.file.read_text(encoding="utf-8")
    orchestrator = Orchestrator(
        config, bus,
        mic=SoundDeviceAudioIn(config.audio),
        speaker=SoundDeviceAudioOut(config.audio),
        wake=OpenWakeWord(config.wake),
        stt=make_stt(config.stt),
        brain=AnthropicBrain(config.brain, persona),
        tts=PiperTextToSpeech(config.tts),
    )
    print(f"Ready. Say the wake word ('{config.wake.model}'). Ctrl+C to stop.")
    await orchestrator.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Inday is going to sleep. Bye!")
