"""Check that the API key in .env works for both classifier models and the chat model.

    python -m app.check_api

Sends one short, fictional sample. Never prints the key.
"""

from __future__ import annotations

import sys
import time

from app.config import get_settings

SAMPLE = (
    "From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\n"
    "Privileged & Confidential\n\n"
    "My advice is no. Uncapped indemnity exposes us to liability. I recommend we hold at 2x fees."
)


def main() -> int:
    settings = get_settings()
    if not settings.anthropic_api_key:
        print("No ANTHROPIC_API_KEY in .env. Add it, then run this again.")
        return 1
    if settings.gate_mode != "full":
        print(f"GATE_MODE is {settings.gate_mode!r}; set GATE_MODE=full in .env to use the model.")
        return 1

    from app.detector import llm
    from app.models import Message
    from app.providers.anthropic_provider import chat

    ok = True
    for mode, model in (("live", settings.classifier_model_fast), ("send", settings.classifier_model_full)):
        start = time.monotonic()
        try:
            a = llm.assess(SAMPLE, mode)
        except llm.DetectorError as exc:
            print(f"✕ {mode:4} classifier ({model}): {exc}")
            ok = False
            continue
        s = a.scores
        print(f"✓ {mode:4} classifier ({model}) in {time.monotonic() - start:.1f}s: "
              f"AC-01 {s.ac01:.2f} AC-02 {s.ac02:.2f} AC-03 {s.ac03:.2f} WP-01 {s.wp01:.2f}")

    start = time.monotonic()
    reply = chat([], "Reply with the single word: ready", "check")
    chat_ok = not reply.startswith("(The assistant could not reply")
    print(f"{'✓' if chat_ok else '✕'} chat model ({settings.chat_model}) in {time.monotonic() - start:.1f}s: {reply[:80]}")
    ok = ok and chat_ok

    print("All good. Restart the server so it picks up the key." if ok else "Something failed; see above.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
