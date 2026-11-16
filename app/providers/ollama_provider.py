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


_loadable: dict[str, bool] = {}  # by model digest: can Ollama load it? Checked once per version.
_broken: list[str] = []          # installed models that failed the check, for the AI models dialog


def _can_load(name: str, digest: str) -> bool:
    """Ask Ollama for the model's details (fast, no weights loaded). A model whose file this
    Ollama can't read fails here, and would fail every chat, so it isn't offered."""
    if digest in _loadable:
        return _loadable[digest]
    req = urllib.request.Request(f"{base_url()}/api/show", data=json.dumps({"model": name}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            ok = r.status == 200
    except urllib.error.HTTPError:
        ok = False          # Ollama answered and said it can't read this model
    except (urllib.error.URLError, OSError):
        return True         # Ollama didn't answer; don't hide a model over a hiccup (chat errors are handled)
    _loadable[digest] = ok
    return ok


def list_models(max_age_s: float = 30.0) -> list[dict]:
    """Installed models that load, cached briefly. Empty if Ollama isn't running."""
    if time.monotonic() - _cache["at"] < max_age_s:
        return _cache["models"]
    models: list[dict] = []
    broken: list[str] = []
    if _local_only(base_url()):
        try:
            with urllib.request.urlopen(f"{base_url()}/api/tags", timeout=1.5) as r:
                for m in json.load(r).get("models", []):
                    if _can_load(m["name"], m.get("digest", m["name"])):
                        models.append({"name": m["name"], "size": m.get("details", {}).get("parameter_size", "")})
                    else:
                        broken.append(m["name"])
        except (urllib.error.URLError, OSError, ValueError):
            models = []
    _cache.update(at=time.monotonic(), models=models)
    _broken[:] = broken
    return models


def unusable_models() -> list[str]:
    """Installed models this Ollama couldn't load at the last check."""
    list_models()
    return list(_broken)


def chat_messages(history: list[Message], text: str, system: str) -> list[dict[str, str]]:
    """The conversation in Ollama's /api/chat shape. Online the browser sends it (D-054)."""
    messages = [{"role": "system", "content": system}] if system else []
    return messages + [{"role": m.role, "content": m.text} for m in history] + [{"role": "user", "content": text}]


def chat(model: str, history: list[Message], text: str, system: str) -> str:
    messages = chat_messages(history, text, system)
    body = json.dumps({"model": model, "messages": messages, "stream": False}).encode()
    req = urllib.request.Request(f"{base_url()}/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)["message"]["content"].strip()
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        return f"(The local model could not reply: {type(exc).__name__}. Is Ollama running?)"
