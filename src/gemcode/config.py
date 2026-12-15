"""Configuration loader for gemcode (~/.gemcode/config.toml + environment variables)."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

ThinkingLevel = Literal["auto", "low", "medium", "high", "xhigh"]


class GemcodeConfig(BaseModel):
    """Runtime configuration for gemcode."""

    primary_model: str = "gemini-4-hydrogen"
    lite_model: str = "gemini-3.5-flash-lite"
    summarizer_model: str = "gemini-3.5-flash-lite"
    default_thinking: ThinkingLevel = "auto"
    window_turns: int = Field(default=4, ge=1, le=20)
    max_tool_steps: int = Field(default=20, ge=1, le=100)
    shell_timeout: int = Field(default=60, ge=5, le=600)
    use_llm_summarizer: bool = True
    auto_approve_writes: bool = False
    allow_outside_workspace: bool = False
    max_retries: int = Field(default=5, ge=1, le=10)
    base_backoff_seconds: float = Field(default=5, ge=1, le=10)


def get_config_path() -> Path:
    """Return the user config file path (~/.gemcode/config.toml)."""
    return Path.home() / ".gemcode" / "config.toml"


def load_config(config_path: Path | None = None) -> GemcodeConfig:
    """Load configuration from TOML file if present, falling back to defaults."""
    target = config_path or get_config_path()
    data: dict[str, object] = {}

    if target.is_file():
        with target.open("rb") as fh:
            parsed = tomllib.load(fh)
        if isinstance(parsed, dict):
            # Support either flat keys or [gemcode] section
            section = parsed.get("gemcode")
            if isinstance(section, dict):
                data.update(section)
            else:
                data.update(parsed)

    return GemcodeConfig.model_validate(data)


def resolve_api_key() -> str | None:
    """Resolve Gemini API key from GEMINI_API_KEY or GOOGLE_API_KEY."""
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")