"""Chat model adapters. The gate runs before any of these is called."""

from __future__ import annotations

from app.config import get_settings
from app.models import ContextItem, Destination, Message


def system_prompt(context: list[ContextItem]) -> str:
    """Instructions and context documents, already cleared by the gate, for the model."""
    parts = [c.text for c in context if c.kind == "instructions"]
    docs = [f"<document title=\"{c.title}\">\n{c.text}\n</document>" for c in context if c.kind == "context"]
    if docs:
        parts.append("Reference material for this chat:\n" + "\n".join(docs))
    return "\n\n".join(parts)


def reply(history: list[Message], text: str, dest: Destination, context: list[ContextItem] | None = None,
          *, model=None, effort: str | None = None) -> str:
    """The reply. A local destination answers with its own model; otherwise the composer's choice
    (model, effort) if given and valid, else the default from settings."""
    context = context or []
    if dest.type == "local" and dest.model:
        from app.providers.ollama_provider import chat as local_chat

        return local_chat(dest.model, history, text, system_prompt(context))
    from app.ai_settings import effective_chat_provider

    provider = model.provider if model else effective_chat_provider()
    model_id = model.id if model else None
    if provider == "anthropic":
        from app.providers.anthropic_provider import chat

        return chat(history, text, dest.label, system_prompt(context), model=model_id, effort=effort)
    if provider == "openai":
        from app.providers.openai_provider import chat as openai_chat

        return openai_chat(history, text, dest.label, system_prompt(context), model=model_id, effort=effort)
    from app.providers.simulated_provider import chat as simulated

    return simulated(history, text, dest.label, context)


def model_label(dest: Destination) -> str:
    """Which model answers at this destination, for the picker."""
    if dest.type == "local":
        return f"{dest.model} (Ollama, local)"
    from app.ai_settings import effective_chat_provider

    settings = get_settings()
    provider = effective_chat_provider()
    if provider == "anthropic":
        return settings.chat_model
    if provider == "openai":
        return f"{settings.openai_model} (ChatGPT)"
    return "Simulated replies (no API key)"
