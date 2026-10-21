"""Chat model adapters. The gate runs before any of these is called."""

from __future__ import annotations

from app.config import get_settings
from app.models import Message


def reply(history: list[Message], text: str, destination_label: str) -> str:
    settings = get_settings()
    if settings.chat_provider == "anthropic" and settings.anthropic_api_key:
        from app.providers.anthropic_provider import chat

        return chat(history, text, destination_label)
    from app.providers.simulated_provider import chat as simulated

    return simulated(history, text, destination_label)
