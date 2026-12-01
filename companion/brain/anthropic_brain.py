from collections.abc import AsyncIterator

import anthropic

from companion.brain.base import Turn
from companion.config import BrainConfig


class AnthropicBrain:
    def __init__(self, config: BrainConfig, persona: str):
        self._config = config
        self._client = anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY
        # The persona never changes, so mark it for caching:
        # later calls read it from cache at a tenth of the price.
        self._system = [{
            "type": "text",
            "text": persona,
            "cache_control": {"type": "ephemeral"},
        }]
        self.last_usage = None

    async def think(self, history: list[Turn]) -> AsyncIterator[str]:
        messages = [{"role": t.role, "content": t.text} for t in history]
        async with self._client.messages.stream(
            model=self._config.model,
            max_tokens=self._config.max_tokens,
            system=self._system,
            output_config={"effort": self._config.effort},
            messages=messages,
        ) as stream:
            async for text in stream.text_stream:
                yield text
            final = await stream.get_final_message()
            self.last_usage = final.usage