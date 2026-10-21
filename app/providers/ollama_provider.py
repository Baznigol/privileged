"""Chat with a model running locally in Ollama. Nothing leaves this machine.

Uses Ollama's HTTP API (default http://localhost:11434) with the standard library only.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from app.models import Message

_cache: dict = {"at": 0.0, "models": []}


def base_url() -> str:
    return os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")


def _local_only(url: str) -> bool:
    """A 'local' destination must really be local, or the tier would be a lie."""
    host = url.split("://", 1)[-1].split("/", 1)[0].split(":")[0]
    return host in ("localhost", "127.0.0.1", "::1", "[::1]")


def list_models(max_age_s: float = 30.0) -> list[dict]:
    """Installed models, cached briefly. Empty if Ollama isn't running."""
    if time.monotonic() - _cache["at"] < max_age_s:
        return _cache["models"]
    models: list[dict] = []
    if _local_only(base_url()):
        try:
            with urllib.request.urlopen(f"{base_url()}/api/tags", timeout=1.5) as r:
                for m in json.load(r).get("models", []):
                    models.append({"name": m["name"], "size": m.get("details", {}).get("parameter_size", "")})
        except (urllib.error.URLError, OSError, ValueError):
            models = []
    _cache.update(at=time.monotonic(), models=models)
    return models


def chat(model: str, history: list[Message], text: str, system: str) -> str:
    messages = [{"role": "system", "content": system}] if system else []
    messages += [{"role": m.role, "content": m.text} for m in history] + [{"role": "user", "content": text}]
    body = json.dumps({"model": model, "messages": messages, "stream": False}).encode()
    req = urllib.request.Request(f"{base_url()}/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)["message"]["content"].strip()
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        return f"(The local model could not reply: {type(exc).__name__}. Is Ollama running?)"
