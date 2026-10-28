"""Element scoring by a model, validated by Pydantic. Any failure raises DetectorError (-> Yellow).

Two backends (CLASSIFIER_PROVIDER):
  anthropic  Claude through the API (the default)
  ollama     a model on this computer through Ollama: zero egress, so the classifier call
             itself discloses nothing (CLAUDE.md fail-safes). Must be localhost.

v2 (D-030) adds an evidence check and several independent runs; see assess_runs().
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel, Field, ValidationError

from app.config import get_policy, get_settings
from app.models import ContentAssessment, ElementScores, EvidenceSpan

PROMPT_DIR = Path(__file__).parent / "prompts"
PROMPTS = {"v1": "score_elements_v1", "v2": "score_elements_v2"}
# Backward-compatible names for the v1 prompt.
PROMPT_VERSION = PROMPTS["v1"]
PROMPT_PATH = PROMPT_DIR / f"{PROMPT_VERSION}.txt"


# Token usage across classifier calls in this process (the eval runner reports cost from it).
import threading
USAGE = {"calls": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
_usage_lock = threading.Lock()


def _record_usage(usage) -> None:
    if usage is None:
        return
    with _usage_lock:
        USAGE["calls"] += 1
        USAGE["input"] += getattr(usage, "input_tokens", 0) or 0
        USAGE["output"] += getattr(usage, "output_tokens", 0) or 0
        USAGE["cache_read"] += getattr(usage, "cache_read_input_tokens", 0) or 0
        USAGE["cache_write"] += getattr(usage, "cache_creation_input_tokens", 0) or 0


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
def _prompt(version: str = "v1") -> str:
    return (PROMPT_DIR / f"{PROMPTS[version]}.txt").read_text()


@lru_cache
def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=get_settings().anthropic_api_key, max_retries=1)


def _timeout_s(mode: str) -> float:
    policy = get_policy()["detector"]
    return (policy["live_timeout_ms"] if mode == "live" else policy["send_timeout_ms"]) / 1000


def _call_anthropic(text: str, mode: str, version: str) -> _LLMScores:
    settings = get_settings()
    policy = get_policy()["detector"]
    model = settings.classifier_model_fast if mode == "live" else settings.classifier_model_full
    effort = policy["effort_live"] if mode == "live" else policy["effort_send"]
    try:
        # A short connect timeout, so a dead network fails fast to Review needed instead of hanging.
        timeout = anthropic.Timeout(_timeout_s(mode), connect=min(3.0, _timeout_s(mode)))
        response = _client().with_options(timeout=timeout).messages.parse(
            model=model,
            max_tokens=2048,
            # Frozen prompt first, cached; user text after it.
            system=[{"type": "text", "text": _prompt(version), "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": f"<content>\n{text}\n</content>"}],
            output_format=_LLMScores,
            output_config={"effort": effort},
        )
    except anthropic.APIError as exc:  # includes timeouts and connection errors
        raise DetectorError(f"classifier call failed: {type(exc).__name__}") from exc
    except Exception as exc:  # validation errors and anything unexpected
        raise DetectorError(f"classifier output invalid: {type(exc).__name__}") from exc
    _record_usage(getattr(response, "usage", None))
    if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
        raise DetectorError(f"classifier stopped: {response.stop_reason}")
    return response.parsed_output


def _call_ollama(text: str, mode: str, version: str) -> _LLMScores:
    from app.providers.ollama_provider import _local_only, base_url

    if not _local_only(base_url()):
        raise DetectorError("the Ollama classifier must run on this computer")
    body = {
        "model": get_settings().classifier_model_local,
        "stream": False,
        "format": _LLMScores.model_json_schema(),  # Ollama constrains output to this schema
        "messages": [{"role": "system", "content": _prompt(version)},
                     {"role": "user", "content": f"<content>\n{text}\n</content>"}],
    }
    req = urllib.request.Request(f"{base_url()}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    # Local models are slower than the API; allow the send timeout even for live checks.
    try:
        with urllib.request.urlopen(req, timeout=max(_timeout_s(mode), _timeout_s("send"))) as r:
            content = json.load(r)["message"]["content"]
        return _LLMScores.model_validate_json(content)
    except (urllib.error.URLError, OSError, KeyError, ValueError, ValidationError) as exc:
        raise DetectorError(f"local classifier failed: {type(exc).__name__}") from exc


def _locate(text: str, evidence: list[_Evidence]) -> list[EvidenceSpan]:
    spans: list[EvidenceSpan] = []
    for ev in evidence:
        start = text.find(ev.quote)
        if start >= 0 and ev.quote:
            spans.append(EvidenceSpan(start=start, end=start + len(ev.quote), text=ev.quote, rule_id=ev.element))
    return spans


def check_evidence(out: _LLMScores, spans: list[EvidenceSpan], floor: float) -> tuple[_LLMScores, list[str]]:
    """v2: a score above the floor counts in full only if a verbatim quote supports it.

    An unsupported AC-01, AC-03 or WP-01 score is capped at the floor: it can still ask for a
    human look (possible → Yellow) but cannot make content likely (Red) or let it count as
    clean. Discarding it outright turned real catches into misses (S-060, D-030), and a miss
    costs more than a false flag. An unsupported marking flag is cleared: the rules detect
    labels themselves. AC-02 is left alone: it is merged cautiously (min) anyway.
    """
    supported = {s.rule_id for s in spans}
    names = {"ac01": "AC-01", "ac03": "AC-03", "wp01": "WP-01"}
    updates: dict = {}
    notes: list[str] = []
    for field, rule in names.items():
        score = getattr(out, field)
        if score > floor and rule not in supported:
            updates[field] = floor
            notes.append(f"The model's {rule} score ({score:.2f}) was capped at {floor:.2f}: no quote from the text supports it.")
    if out.markings and "MK-01" not in supported:
        updates["markings"] = False
        notes.append("The model reported a privilege label but quoted none, so it was ignored.")
    return (out.model_copy(update=updates) if updates else out), notes


def _assessment(out: _LLMScores, spans: list[EvidenceSpan], notes: list[str]) -> ContentAssessment:
    return ContentAssessment(
        scores=ElementScores(ac01=out.ac01, ac02=out.ac02, ac03=out.ac03, wp01=out.wp01),
        markings=out.markings,
        dual_purpose=out.dual_purpose,
        third_party_present=out.third_party_present,
        evidence=spans,
        notes=notes,
        rationale=out.rationale,
        source="llm",
    )


def assess(text: str, mode: Literal["live", "send"], *, version: str = "v1", evidence_check: bool = False) -> ContentAssessment:
    """One model reading of the text."""
    call = _call_ollama if get_settings().classifier_provider == "ollama" else _call_anthropic
    out = call(text, mode, version)
    spans = _locate(text, out.evidence)
    notes: list[str] = []
    if evidence_check:
        out, notes = check_evidence(out, spans, get_policy()["content_levels"]["possible"]["any_element_min"])
    return _assessment(out, spans, notes)


def assess_runs(text: str, mode: Literal["live", "send"], n: int, *, version: str = "v2") -> list[ContentAssessment]:
    """n independent readings, in parallel, each evidence-checked (v2).

    One failed run is tolerated when at least two succeed; otherwise the check fails
    (DetectorError -> Yellow).
    """
    if n <= 1:
        return [assess(text, mode, version=version, evidence_check=True)]
    with ThreadPoolExecutor(max_workers=n) as pool:
        futures = [pool.submit(assess, text, mode, version=version, evidence_check=True) for _ in range(n)]
        runs, errors = [], []
        for f in futures:
            try:
                runs.append(f.result())
            except DetectorError as exc:
                errors.append(exc)
    if len(runs) < 2 or len(errors) > 1:
        raise DetectorError(f"{len(errors)} of {n} classifier runs failed")
    return runs
