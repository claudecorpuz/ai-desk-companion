import asyncio

from dotenv import load_dotenv

from companion.brain.anthropic_brain import AnthropicBrain
from companion.brain.base import Turn
from companion.brain.reply import TagSplitter
from companion.config import load_config


async def chat() -> None:
    config = load_config()
    persona = config.persona.file.read_text(encoding="utf-8")
    brain = AnthropicBrain(config.brain, persona)
    history: list[Turn] = []
    keep = config.brain.history_turns * 2      # a turn = your line + Inday's reply

    print("Chat with Inday. Type 'quit' to stop.\n")
    while True:
        line = (await asyncio.to_thread(input, "You: ")).strip()
        if line.lower() in ("quit", "exit"):
            break
        if not line:
            continue

        history.append(Turn("user", line))
        splitter = TagSplitter(config.persona.moods, config.persona.langs)
        raw: list[str] = []                    # the full reply, tag included

        print("Inday: ", end="", flush=True)
        async for piece in brain.think(history):
            raw.append(piece)
            print(splitter.feed(piece), end="", flush=True)
        print(splitter.finish())

        tag = splitter.tag
        print("  (ignored)\n" if tag.ignore else f"  ({tag.mood}, {tag.lang})\n")

        history.append(Turn("assistant", "".join(raw)))
        if len(history) > keep:
            del history[: len(history) - keep]  # drop the oldest turns


if __name__ == "__main__":
    load_dotenv()
    try:
        asyncio.run(chat())
    except KeyboardInterrupt:
        print("\nBye!")