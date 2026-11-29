"""Configuration management for the AI Investigation Engine."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Literal

from dotenv import load_dotenv

# Load environment variables from a .env file if present
load_dotenv()

ProviderType = Literal["gemini", "mock"]
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

# Common placeholder values that must be treated as unconfigured credentials
_PLACEHOLDER_API_KEYS = frozenset(
    {
        "your_gemini_api_key_here",
        "your-gemini-api-key-here",
        "your_api_key_here",
        "your-api-key-here",
        "changeme",
        "replace_me",
        "replace-me",
        "api_key_here",
    }
)


def _normalize_api_key(raw_key: str | None) -> str | None:
    """Strips whitespace and treats blank or obvious placeholder keys as missing (None)."""
    if raw_key is None:
        return None
    cleaned = raw_key.strip()
    if not cleaned or cleaned.lower() in _PLACEHOLDER_API_KEYS:
        return None
    return cleaned


@dataclass(frozen=True)
class EngineConfig:
    """Configuration settings for the AI On-Call Engineer Investigation Engine.

    Attributes:
        llm_provider: Which LLM backend to use ('mock' or 'gemini'). Defaults to 'mock'.
        gemini_api_key: API key for Google Gemini (read from GEMINI_API_KEY; hidden from repr).
        model_name: Target model identifier (default: 'gemini-2.5-flash').
        timeout_seconds: Network timeout for LLM requests in seconds.
        temperature: Sampling temperature for deterministic analysis.
    """

    llm_provider: str = "mock"
    gemini_api_key: str | None = field(default=None, repr=False)
    model_name: str = DEFAULT_GEMINI_MODEL
    timeout_seconds: float = 30.0
    temperature: float = 0.1

    def __post_init__(self) -> None:
        object.__setattr__(self, "gemini_api_key", _normalize_api_key(self.gemini_api_key))
        normalized_model = (self.model_name or "").strip() or DEFAULT_GEMINI_MODEL
        object.__setattr__(self, "model_name", normalized_model)

    @classmethod
    def from_env(cls, provider_override: str | None = None) -> EngineConfig:
        """Loads configuration from environment variables safely."""
        provider = (
            provider_override
            or os.getenv("LLM_PROVIDER", "mock")
        ).strip().lower()

        api_key = _normalize_api_key(os.getenv("GEMINI_API_KEY"))

        model_name = (os.getenv("LLM_MODEL") or "").strip() or DEFAULT_GEMINI_MODEL

        timeout_raw = os.getenv("LLM_TIMEOUT_SECONDS", "30.0").strip()
        try:
            timeout_seconds = float(timeout_raw)
            if timeout_seconds <= 0:
                raise ValueError("Timeout must be positive.")
        except ValueError:
            timeout_seconds = 30.0

        temp_raw = os.getenv("LLM_TEMPERATURE", "0.1").strip()
        try:
            temperature = float(temp_raw)
            if not (0.0 <= temperature <= 2.0):
                raise ValueError("Temperature out of range.")
        except ValueError:
            temperature = 0.1

        return cls(
            llm_provider=provider,
            gemini_api_key=api_key,
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            temperature=temperature,
        )
