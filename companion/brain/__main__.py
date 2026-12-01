import asyncio
import sys

from dotenv import load_dotenv

from companion.brain.anthropic_brain import AnthropicBrain
from companion.brain.base import Turn
from companion.config import load_config


async def main(question: str) -> None:
    config = load_config()
    persona = config.persona.file.read_text(encoding="utf-8")
    brain = AnthropicBrain(config.brain, persona)

    async for piece in brain.think([Turn("user", question)]):
        print(piece, end="", flush=True)
    print()

    u = brain.last_usage
    print(f"[in={u.input_tokens} cache_write={u.cache_creation_input_tokens} "
          f"cache_read={u.cache_read_input_tokens} out={u.output_tokens}]")


if __name__ == "__main__":
    load_dotenv()
    question = " ".join(sys.argv[1:]) or "Hi Inday, are you awake?"
    asyncio.run(main(question))