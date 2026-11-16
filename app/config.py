"""Settings from .env plus the YAML files under config/."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader (KEY=value lines). Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.split(" #", 1)[0].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str
    openai_api_key: str
    auth_mode: str          # "password" (the app) | "header" (tests: X-User)
    demo_password: str
    openai_model: str
    chat_provider: str
    chat_model: str
    classifier_model_fast: str
    classifier_model_full: str
    classifier_provider: str  # "anthropic" | "ollama" (a model on this computer: zero egress)
    classifier_model_local: str
    gate_mode: str          # "full" | "rules_only"
    audit_raw_text_debug: bool
    db_path: Path
    demo_mode: bool         # the recording instance (scripts/demo.sh): allows a one-call reset
    hosted: bool            # online (D-052, D-056): own accounts, hardened, per-account workspaces

    @property
    def llm_enabled(self) -> bool:
        if self.gate_mode != "full":
            return False
        if self.classifier_provider == "ollama":
            return bool(self.classifier_model_local)
        return bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    _load_dotenv(ROOT / ".env")
    return Settings(
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
        auth_mode=os.environ.get("AUTH_MODE", "password"),
        demo_password=os.environ.get("DEMO_PASSWORD", "page"),
        openai_model=os.environ.get("OPENAI_MODEL", "gpt-5-mini"),
        chat_provider=os.environ.get("CHAT_PROVIDER", "anthropic"),
        chat_model=os.environ.get("CHAT_MODEL", "claude-sonnet-5-5"),
        classifier_model_fast=os.environ.get("CLASSIFIER_MODEL_FAST", "claude-haiku-5-5"),
        classifier_model_full=os.environ.get("CLASSIFIER_MODEL_FULL", "claude-sonnet-5-5"),
        classifier_provider=os.environ.get("CLASSIFIER_PROVIDER", "anthropic"),
        classifier_model_local=os.environ.get("CLASSIFIER_MODEL_LOCAL", "llama3.2:latest"),
        gate_mode=os.environ.get("GATE_MODE", "full"),
        audit_raw_text_debug=os.environ.get("AUDIT_RAW_TEXT_DEBUG", "false").lower() == "true",
        db_path=Path(os.environ.get("PP_DB_PATH", ROOT / "privilege_perimeter.db")),
        demo_mode=os.environ.get("DEMO_MODE", "false").lower() == "true",
        hosted=os.environ.get("HOSTED", "false").lower() == "true",
    )


def hosted_problems(settings: Settings) -> list[str]:
    """Why this configuration must not run online (D-052). Empty when it is safe, or when not hosted."""
    if not settings.hosted:
        return []
    problems = []
    if settings.auth_mode != "password":
        problems.append("AUTH_MODE must be 'password': the test-only X-User header would let anyone claim any identity.")
    if settings.demo_mode:
        problems.append("DEMO_MODE must be off: it allows wiping the database with one request.")
    if settings.audit_raw_text_debug:
        problems.append("AUDIT_RAW_TEXT_DEBUG must be off: the privilege log stores hashes, never text.")
    if settings.classifier_provider == "ollama":
        problems.append("CLASSIFIER_PROVIDER can't be 'ollama' online: there is no local model on the server.")
    return problems


def _load_yaml(name: str) -> Any:
    return yaml.safe_load((CONFIG_DIR / name).read_text())


@lru_cache
def get_policy() -> dict[str, Any]:
    return _load_yaml("policy.yaml")


@lru_cache
def get_legal_team() -> dict[str, Any]:
    return _load_yaml("legal_team.yaml")


@lru_cache
def get_destinations_raw() -> list[dict[str, Any]]:
    return _load_yaml("destinations.yaml")
