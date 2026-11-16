"""AI model settings from inside the app (D-029): Claude, ChatGPT (OpenAI) and Ollama.

Keys are written to the local .env file only. They are never returned to the browser,
logged, or stored in the database; the UI sees whether a key is set and its last four
characters. Only an attorney may change these settings.

Claude does two jobs: it reads each message alongside the rules (the classifier) and it
can answer chats. ChatGPT can answer chats only; the privilege check never depends on it.
Ollama models run on this computer and appear as their own destinations.
"""

from __future__ import annotations

import os
import re
import time

import anthropic
import httpx

from app.config import ROOT, get_settings

ENV_PATH = ROOT / ".env"
PROVIDERS = ("anthropic", "openai")
CHAT_PROVIDERS = ("anthropic", "openai", "simulated")
ENV_KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
_KEY_RE = {"anthropic": re.compile(r"^sk-ant-[A-Za-z0-9_\-]{20,}$"), "openai": re.compile(r"^sk-[A-Za-z0-9_\-]{20,}$")}
_KEY_HINT = {"anthropic": "sk-ant-", "openai": "sk-"}
OPENAI_URL = "https://api.openai.com/v1"
# Picked in order when no model is named and the key can use it.
OPENAI_PREFERRED = ("gpt-5-mini", "gpt-5", "gpt-4.1-mini", "gpt-4.1", "gpt-4o-mini", "gpt-4o")


class SettingsError(ValueError):
    """A value that is malformed or that the provider did not accept."""


def _hint(key: str) -> dict:
    # Online, not even the last four characters leave the server (D-052).
    hint = key[-4:] if key and not get_settings().hosted else None
    return {"has_key": bool(key), "hint": hint}


def status() -> dict:
    from app.providers.ollama_provider import base_url, list_models, unusable_models

    s = get_settings()
    return {
        "anthropic": {**_hint(s.anthropic_api_key), "model": s.chat_model if s.anthropic_api_key else None},
        "openai": {**_hint(s.openai_api_key), "model": s.openai_model if s.openai_api_key else None},
        "ollama": {"url": base_url(), "models": [m["name"] for m in list_models()], "unusable": unusable_models()},
        "chat_provider": effective_chat_provider(),
        "chat_model": chat_model(),
    }


def chat_model() -> str | None:
    """The model that answers chats right now, or None when replies are simulated."""
    s = get_settings()
    return {"anthropic": s.chat_model, "openai": s.openai_model}.get(effective_chat_provider())


def effective_chat_provider() -> str:
    """The provider that will actually answer: the chosen one if it has a key, else simulated."""
    s = get_settings()
    if s.chat_provider == "anthropic" and s.anthropic_api_key:
        return "anthropic"
    if s.chat_provider == "openai" and s.openai_api_key:
        return "openai"
    return "simulated"


def _write_env(updates: dict[str, str]) -> None:
    lines = ENV_PATH.read_text().splitlines() if ENV_PATH.exists() else []
    out, seen = [], set()
    for line in lines:
        name = line.split("=", 1)[0].strip()
        if name in updates:
            out.append(f"{name}={updates[name]}")
            seen.add(name)
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in updates.items() if k not in seen]
    ENV_PATH.write_text("\n".join(out) + "\n")
    os.chmod(ENV_PATH, 0o600)
    os.environ.update(updates)
    _reload()


def _reload() -> None:
    """Pick up new settings without a restart."""
    from app.detector import llm
    from app.providers import anthropic_provider, ollama_provider

    get_settings.cache_clear()
    llm._client.cache_clear()
    anthropic_provider._client.cache_clear()
    ollama_provider._cache["at"] = 0.0
    ollama_provider._loadable.clear()
    _MODEL_CACHE.clear()


def _verify_anthropic(key: str) -> None:
    """One cheap, content-free call (list models) to confirm the key works."""
    try:
        anthropic.Anthropic(api_key=key, max_retries=0, timeout=10).models.list(limit=1)
    except anthropic.AuthenticationError:
        raise SettingsError("Anthropic didn't accept that key. Check it and try again.")
    except anthropic.PermissionDeniedError:
        raise SettingsError("That key doesn't have access to the API.")
    except anthropic.APIConnectionError:
        raise SettingsError("Couldn't reach Anthropic to check the key. Check your connection.")


def _openai_models(key: str) -> list[str]:
    try:
        r = httpx.get(f"{OPENAI_URL}/models", headers={"Authorization": f"Bearer {key}"}, timeout=10)
    except httpx.HTTPError:
        raise SettingsError("Couldn't reach OpenAI to check the key. Check your connection.")
    if r.status_code in (401, 403):
        raise SettingsError("OpenAI didn't accept that key. Check it and try again.")
    r.raise_for_status()
    return [m["id"] for m in r.json().get("data", [])]


def _pick_openai_model(available: list[str], wanted: str | None) -> str:
    if wanted:
        if wanted not in available:
            raise SettingsError(f"{wanted} isn't available to this key.")
        return wanted
    for m in OPENAI_PREFERRED:
        if m in available:
            return m
    chat = sorted((m for m in available if m.startswith("gpt-")), reverse=True)
    if not chat:
        raise SettingsError("This key can't use any chat models.")
    return chat[0]


# ---- which models each key can use ----

_MODEL_CACHE: dict[str, tuple[float, list[dict]]] = {}
_MODEL_TTL_S = 300
# OpenAI lists every model the key can reach; keep the ones that chat.
_OPENAI_CHAT_PREFIXES = ("gpt-", "chatgpt-", "o1", "o3", "o4")
_OPENAI_NOT_CHAT = ("audio", "realtime", "tts", "transcribe", "image", "embedding", "search", "moderation", "instruct")


def _anthropic_models(key: str) -> list[dict]:
    """The Claude models this key can use (Models API; content-free)."""
    try:
        page = anthropic.Anthropic(api_key=key, max_retries=0, timeout=10).models.list(limit=100)
    except anthropic.AuthenticationError:
        raise SettingsError("Anthropic didn't accept the saved key.")
    except anthropic.APIError:
        raise SettingsError("Couldn't reach Anthropic to list models.")
    return [{"id": m.id, "label": getattr(m, "display_name", None) or m.id} for m in page.data]


def _openai_chat_models(key: str) -> list[dict]:
    ids = [m for m in _openai_models(key)
           if m.startswith(_OPENAI_CHAT_PREFIXES) and not any(x in m for x in _OPENAI_NOT_CHAT)]
    return [{"id": m, "label": m} for m in sorted(ids, reverse=True)]


def available_models(provider: str, *, refresh: bool = False) -> list[dict]:
    """[{id, label}] for a provider with a saved key, cached for five minutes. [] without a key."""
    s = get_settings()
    key = {"anthropic": s.anthropic_api_key, "openai": s.openai_api_key}.get(provider)
    if not key:
        return []
    hit = _MODEL_CACHE.get(provider)
    if hit and not refresh and time.monotonic() - hit[0] < _MODEL_TTL_S:
        return hit[1]
    models = _anthropic_models(key) if provider == "anthropic" else _openai_chat_models(key)
    _MODEL_CACHE[provider] = (time.monotonic(), models)
    return models


def models_by_provider(*, refresh: bool = False) -> dict:
    """Models for every provider with a key; a provider that can't be reached reports an error instead."""
    out: dict = {"anthropic": [], "openai": [], "errors": {}}
    for provider in PROVIDERS:
        try:
            out[provider] = available_models(provider, refresh=refresh)
        except SettingsError as exc:
            out["errors"][provider] = str(exc)
    return out


def set_chat_model(provider: str, model: str) -> dict:
    """Choose the model that answers chats. It must be one this key can use."""
    if provider not in PROVIDERS:
        raise SettingsError(f"Unknown provider: {provider}")
    if not available_models(provider):
        raise SettingsError("Add a key for that provider first.")
    if model not in {m["id"] for m in available_models(provider)}:
        raise SettingsError(f"{model} isn't available to this key.")
    _write_env({"CHAT_PROVIDER": provider, ("CHAT_MODEL" if provider == "anthropic" else "OPENAI_MODEL"): model})
    return status()


def save_key(provider: str, key: str, *, model: str | None = None, check: bool = True) -> dict:
    if provider not in PROVIDERS:
        raise SettingsError(f"Unknown provider: {provider}")
    key = key.strip()
    if not _KEY_RE[provider].match(key) or (provider == "openai" and key.startswith("sk-ant-")):
        raise SettingsError(f"That doesn't look like a {'Claude' if provider == 'anthropic' else 'ChatGPT'} API key "
                            f"(it should start with {_KEY_HINT[provider]}).")
    updates = {ENV_KEYS[provider]: key}
    if provider == "anthropic":
        if check:
            _verify_anthropic(key)
    else:
        model = model.strip() if model else None
        updates["OPENAI_MODEL"] = _pick_openai_model(_openai_models(key), model) if check else (model or OPENAI_PREFERRED[0])
    # The first key added also becomes the one that answers chats.
    if effective_chat_provider() == "simulated":
        updates["CHAT_PROVIDER"] = provider
    _write_env(updates)
    return status()


def remove_key(provider: str) -> dict:
    if provider not in PROVIDERS:
        raise SettingsError(f"Unknown provider: {provider}")
    _write_env({ENV_KEYS[provider]: ""})
    return status()


def set_chat_provider(provider: str) -> dict:
    if provider not in CHAT_PROVIDERS:
        raise SettingsError(f"Unknown provider: {provider}")
    s = get_settings()
    if provider == "anthropic" and not s.anthropic_api_key or provider == "openai" and not s.openai_api_key:
        raise SettingsError("Add a key for that provider first.")
    _write_env({"CHAT_PROVIDER": provider})
    return status()


def set_ollama_url(url: str) -> dict:
    from app.providers.ollama_provider import _local_only

    url = url.strip().rstrip("/")
    if not re.match(r"^https?://", url):
        raise SettingsError("Enter a web address, like http://localhost:11434.")
    if not _local_only(url):
        # A remote server isn't "on this device", so calling it local would misstate the tier.
        raise SettingsError("Ollama must run on this computer (localhost) to count as on-device.")
    _write_env({"OLLAMA_URL": url})
    return status()
