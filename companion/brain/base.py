from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


@dataclass
class Turn:
    role: str   # "user" or "assistant"
    text: str


class Brain(Protocol):
    def think(self, history: list[Turn]) -> AsyncIterator[str]:
        """Stream Inday's reply, piece by piece, for this conversation."""
        ...