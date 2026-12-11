import asyncio

from dotenv import load_dotenv

from companion.audio.sounddevice_audio import SoundDeviceAudioIn, SoundDeviceAudioOut
from companion.brain.anthropic_brain import AnthropicBrain
from companion.config import load_config
from companion.ears.factory import make_stt
from companion.ears.openwakeword_wake import OpenWakeWord
from companion.face.runtime import Face
from companion.head.runtime import HeadRuntime
from companion.events import (EventBus, FaceLost, FaceSeen, Greet, HeardNothing, Problem, ReplyDone,
                              ReplySentence, StateChanged, Touched, UserSaid, WakeHeard)
from companion.mouth.factory import make_tts
from companion.orchestrator import Orchestrator
from companion.vision.runtime import VisionRuntime


def console_log(bus: EventBus) -> None:
    """Print what's happening. The face and health page will subscribe the same way."""
    bus.subscribe(StateChanged, lambda e: print(f"  [{e.state.value}]"))
    bus.subscribe(WakeHeard, lambda e: print(f"Wake word ({e.score:.2f})"))
    bus.subscribe(UserSaid, lambda e: print(f"You ({e.via}): {e.text}"))
    bus.subscribe(ReplySentence, lambda e: print(f"July ({e.mood}, {e.lang}): {e.text}"))
    bus.subscribe(ReplyDone, lambda e: print("July ignored that.") if e.ignored else None)
    bus.subscribe(Problem, lambda e: print(f"[problem in {e.where}] {e.message}"))
    bus.subscribe(HeardNothing, lambda e: print(f"(heard nothing in {e.audio_seconds:.1f} s"
                                                f"{': ' + e.note if e.note else ''})"))
    bus.subscribe(Touched, lambda e: print(f"(touched: {e.gesture})"))
    bus.subscribe(FaceSeen, lambda e: print(f"(sees {e.name or 'someone'})") if e.new else None)
    bus.subscribe(FaceLost, lambda e: print("(nobody in view)"))
    bus.subscribe(Greet, lambda e: print(f"(would like to greet {e.name})"))


async def main() -> None:
    load_dotenv()  # API keys from .env
    config = load_config()
    bus = EventBus()
    console_log(bus)

    print("Waking July up...")
    persona = config.persona.file.read_text(encoding="utf-8")
    orchestrator = Orchestrator(
        config, bus,
        mic=SoundDeviceAudioIn(config.audio),
        speaker=SoundDeviceAudioOut(config.audio),
        wake=OpenWakeWord(config.wake),
        stt=make_stt(config.stt),
        brain=AnthropicBrain(config.brain, persona),
        tts=make_tts(config.tts),
    )
    face = Face.start(config, bus)  # subscribes to the bus; the orchestrator doesn't know
    head = HeadRuntime.start(config, bus)  # the same: turns his head along with the conversation
    # In roll mode the camera leans with the head: vision turns each picture back by this much
    lean = (lambda: head.head.position[1]) if head and config.head.tilt_mode == "roll" else (lambda: 0.0)
    vision = VisionRuntime.start(config, bus, lean)  # sees faces, follows them, asks for hellos
    print(f"Ready. Say the wake word ('{config.wake.model}'). Ctrl+C to stop.")
    try:
        await orchestrator.run()
    finally:
        if vision:
            await vision.close()
        if head:
            await head.close()  # back to the middle, then the servos relax
        if face:
            await face.close()  # blank the screen and switch the backlight off


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("July is going to sleep. Bye!")
