"""Anthropic client factory. The API key never leaves the backend process."""

from __future__ import annotations

from anthropic import AsyncAnthropic

from app.core.config import Settings, get_settings

_client: AsyncAnthropic | None = None


class AnthropicNotConfiguredError(RuntimeError):
    """Raised when ANTHROPIC_API_KEY / agent / environment IDs are missing."""


def get_anthropic_client(settings: Settings | None = None) -> AsyncAnthropic:
    global _client
    settings = settings or get_settings()
    if settings.anthropic_api_key is None:
        raise AnthropicNotConfiguredError("ANTHROPIC_API_KEY is not set in .env")
    if _client is None:
        _client = AsyncAnthropic(
            api_key=settings.anthropic_api_key.get_secret_value(),
            max_retries=3,
            timeout=120.0,
        )
    return _client


def set_anthropic_client(client: AsyncAnthropic | None) -> None:
    """Replace the shared client (used by tests to inject a fake)."""
    global _client
    _client = client
