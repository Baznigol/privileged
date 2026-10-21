"""Element scoring by Claude, validated by Pydantic. Any failure raises DetectorError (-> Yellow)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

from app.config import get_policy, get_settings
from app.models import ContentAssessment, ElementScores, EvidenceSpan

PROMPT_VERSION = "score_elements_v1"
PROMPT_PATH = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.txt"


class DetectorError(Exception):
    """Timeout, API error, refusal, truncation or invalid output. Callers fail to Yellow."""


class _Evidence(BaseModel):
    quote: str
    element: Literal["AC-01", "AC-02", "AC-03", "WP-01", "MK-01", "DP-01"]


class _LLMScores(BaseModel):
    ac01: float = Field(ge=0, le=1)
    ac02: float = Field(ge=0, le=1)
    ac03: float = Field(ge=0, le=1)
    wp01: float = Field(ge=0, le=1)
    markings: bool
    dual_purpose: bool
    third_party_present: bool
    evidence: list[_Evidence]
    rationale: str


@lru_cache
def _prompt() -> str:
    return PROMPT_PATH.read_text()


@lru_cache
def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=get_settings().anthropic_api_key, max_retries=1)


def _locate(text: str, evidence: list[_Evidence]) -> list[EvidenceSpan]:
    spans: list[EvidenceSpan] = []
    for ev in evidence:
        start = text.find(ev.quote)
        if start >= 0 and ev.quote:
            spans.append(EvidenceSpan(start=start, end=start + len(ev.quote), text=ev.quote, rule_id=ev.element))
    return spans


def assess(text: str, mode: Literal["live", "send"]) -> ContentAssessment:
    settings = get_settings()
    policy = get_policy()["detector"]
    model = settings.classifier_model_fast if mode == "live" else settings.classifier_model_full
    effort = policy["effort_live"] if mode == "live" else policy["effort_send"]
    timeout_s = (policy["live_timeout_ms"] if mode == "live" else policy["send_timeout_ms"]) / 1000

    try:
        response = _client().with_options(timeout=timeout_s).messages.parse(
            model=model,
            max_tokens=2048,
            # Frozen prompt first, cached; user text after it.
            system=[{"type": "text", "text": _prompt(), "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": f"<content>\n{text}\n</content>"}],
            output_format=_LLMScores,
            output_config={"effort": effort},
        )
    except anthropic.APIError as exc:  # includes timeouts and connection errors
        raise DetectorError(f"classifier call failed: {type(exc).__name__}") from exc
    except Exception as exc:  # validation errors and anything unexpected
        raise DetectorError(f"classifier output invalid: {type(exc).__name__}") from exc

    if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
        raise DetectorError(f"classifier stopped: {response.stop_reason}")

    out = response.parsed_output
    return ContentAssessment(
        scores=ElementScores(ac01=out.ac01, ac02=out.ac02, ac03=out.ac03, wp01=out.wp01),
        markings=out.markings,
        dual_purpose=out.dual_purpose,
        third_party_present=out.third_party_present,
        evidence=_locate(text, out.evidence),
        rationale=out.rationale,
        source="llm",
    )
