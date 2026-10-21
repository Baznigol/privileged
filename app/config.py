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
    chat_provider: str
    chat_model: str
    classifier_model_fast: str
    classifier_model_full: str
    gate_mode: str          # "full" | "rules_only"
    audit_raw_text_debug: bool
    db_path: Path

    @property
    def llm_enabled(self) -> bool:
        return self.gate_mode == "full" and bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    _load_dotenv(ROOT / ".env")
    return Settings(
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        chat_provider=os.environ.get("CHAT_PROVIDER", "anthropic"),
        chat_model=os.environ.get("CHAT_MODEL", "claude-sonnet-5-5"),
        classifier_model_fast=os.environ.get("CLASSIFIER_MODEL_FAST", "claude-haiku-5-5"),
        classifier_model_full=os.environ.get("CLASSIFIER_MODEL_FULL", "claude-sonnet-5-5"),
        gate_mode=os.environ.get("GATE_MODE", "full"),
        audit_raw_text_debug=os.environ.get("AUDIT_RAW_TEXT_DEBUG", "false").lower() == "true",
        db_path=Path(os.environ.get("PP_DB_PATH", ROOT / "privilege_perimeter.db")),
    )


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
