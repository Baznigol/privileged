"""Offline stand-in used when no API key is configured. Lets the gate be demoed with zero egress."""

from __future__ import annotations

import re

from app.models import ContextItem, Message


LABEL_RE = re.compile(r"privileged|confidential|work product|anticipation of litigation", re.IGNORECASE)


def _sentences(text: str) -> list[str]:
    """Body sentences without email headers or privilege labels, like a real model's summary."""
    body = [
        ln for ln in text.splitlines()
        if not re.match(r"^\s*(from|to|cc|subject|matter)\s*:", ln, re.IGNORECASE) and not LABEL_RE.search(ln)
    ]
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", " ".join(body)) if len(s.strip()) > 20]


def chat(history: list[Message], text: str, destination_label: str, context: list[ContextItem] | None = None) -> str:
    docs = [c.text for c in (context or []) if c.kind == "context"]
    if re.search(r"\bsummar", text, re.IGNORECASE):
        source = " ".join(docs + [m.text for m in history if m.role == "user"]) or text
        picked = _sentences(source)[:2]
        if picked:
            return "Summary: " + " ".join(picked)
    if re.search(r"\b(draft|rewrite|turn this into|talking points)\b", text, re.IGNORECASE):
        picked = _sentences(text)[:3]
        return "Here's a draft:\n\n" + ("\n".join(f"- {s}" for s in picked) or "- (no content)")
    return (
        f"(Simulated reply: no API key is configured, so nothing left this machine.) "
        f"Your message was cleared for \"{destination_label}\" and would now go to the model."
    )
