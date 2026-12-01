from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    # Reject unknown keys, so a typo like "modle:" fails loudly
    model_config = ConfigDict(extra="forbid")


class BrainConfig(StrictModel):
    provider: Literal["anthropic", "openai", "azure_openai", "ollama"] = "anthropic"
    model: str
    deep_model: str | None = None
    effort: Literal["low", "medium", "high"] = "low"
    max_tokens: int = Field(default=400, gt=0, le=4096)
    history_turns: int = Field(default=20, ge=0)


class PersonaConfig(StrictModel):
    file: Path
    moods: list[str] = Field(min_length=1)
    langs: list[str] = Field(min_length=1)


class AppConfig(StrictModel):
    brain: BrainConfig
    persona: PersonaConfig


def load_config(path: str | Path = "config.yaml") -> AppConfig:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return AppConfig.model_validate(data)