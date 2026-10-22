"""Chat replies from ChatGPT through the OpenAI API (chat completions over HTTPS).

Used only to answer chats after the gate has cleared a message. The privilege check
never depends on OpenAI.
"""

from __future__ import annotations

import httpx

from app.config import get_settings
from app.models import Message

SYSTEM = (
    "You are a helpful assistant inside a demo app. The destination is described to you as '{dest}'. "
    "Be concise. When asked to summarize, give a short plain summary."
)


def chat(history: list[Message], text: str, dest_label: str, system: str) -> str:
    s = get_settings()
    messages = [{"role": "system", "content": SYSTEM.format(dest=dest_label) + ("\n\n" + system if system else "")}]
    messages += [{"role": m.role, "content": m.text} for m in history] + [{"role": "user", "content": text}]
    try:
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=120,
                       headers={"Authorization": f"Bearer {s.openai_api_key}"},
                       json={"model": s.openai_model, "messages": messages})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        return f"(ChatGPT could not reply: {type(exc).__name__}. Check the key in AI models.)"
