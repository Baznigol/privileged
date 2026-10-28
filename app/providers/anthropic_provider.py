"""Chat replies from Claude. Only reached after the gate allows the send."""

from __future__ import annotations

from functools import lru_cache

import anthropic

from app.config import get_settings
from app.models import Message

SYSTEM = (
    "You are a helpful workplace assistant inside a demo app called Privileged. "
    "All companies, people and matters in this conversation are fictional. "
    "Be concise. When asked to summarize, give a short plain summary."
)


@lru_cache
def _client() -> anthropic.Anthropic:
    # Fail fast when the network is down (connect), but give long replies time to finish (read).
    return anthropic.Anthropic(api_key=get_settings().anthropic_api_key, max_retries=1,
                               timeout=anthropic.Timeout(120.0, connect=5.0))


def chat(history: list[Message], text: str, destination_label: str, extra_system: str = "",
         *, model: str | None = None, effort: str | None = None) -> str:
    messages = [{"role": m.role, "content": m.text} for m in history] + [{"role": "user", "content": text}]
    try:
        response = _client().messages.create(
            model=model or get_settings().chat_model,
            max_tokens=4096,
            system=SYSTEM + ("\n\n" + extra_system if extra_system else ""),
            messages=messages,
            output_config={"effort": effort or "medium"},
        )
    except (anthropic.APIConnectionError, anthropic.APITimeoutError):
        return "(No reply: the AI service couldn't be reached. The privilege check still ran and was logged.)"
    except anthropic.APIError as exc:
        return f"(The assistant could not reply: {type(exc).__name__}.)"
    if response.stop_reason == "refusal":
        return "(The assistant declined to answer this request.)"
    return "".join(block.text for block in response.content if block.type == "text").strip()
