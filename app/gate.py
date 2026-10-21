"""Glue between detectors, destinations, session taint and the pure policy function."""

from __future__ import annotations

from typing import Literal

from app.config import get_policy, get_settings
from app.destinations import get_destination, tier_for, with_counsel_direction
from app.detector import llm, rules
from app.models import ContentAssessment, Level, Verdict
from app.policy import content_level, decide


def _merge(rule_a: ContentAssessment, llm_a: ContentAssessment) -> ContentAssessment:
    """Rules are a floor: element-wise cautious merge, flags OR'd, evidence unioned."""
    return ContentAssessment(
        scores=rule_a.scores.merged_max(llm_a.scores),
        markings=rule_a.markings or llm_a.markings,
        dual_purpose=rule_a.dual_purpose or llm_a.dual_purpose,
        third_party_present=rule_a.third_party_present or llm_a.third_party_present,
        forwarded_outside=rule_a.forwarded_outside,
        common_interest=rule_a.common_interest,
        notes=rule_a.notes,
        evidence=rule_a.evidence + [e for e in llm_a.evidence if e not in rule_a.evidence],
        rationale=llm_a.rationale or rule_a.rationale,
        source="combined",
    )


def assess_text(text: str, mode: Literal["live", "send"]) -> tuple[ContentAssessment, Level, bool]:
    """Returns (assessment, rules-only level, detector_error)."""
    cfg = get_policy()
    rule_a = rules.assess(text)
    rules_level = content_level(rule_a.scores, rule_a.markings, rule_a.dual_purpose, cfg)
    if not get_settings().llm_enabled:
        return rule_a, rules_level, False
    try:
        return _merge(rule_a, llm.assess(text, mode)), rules_level, False
    except llm.DetectorError:
        return rule_a, rules_level, True


def window_level(history_user_turns: list[str], text: str) -> Level:
    """Rules-only assessment of recent user turns plus this message (split-message evasion, D-005)."""
    if not history_user_turns:
        return Level.none
    cfg = get_policy()
    a = rules.assess("\n".join(history_user_turns + [text]))
    return content_level(a.scores, a.markings, a.dual_purpose, cfg)


def turn_level(text: str, prior_user_turns: list[str]) -> Level:
    """Level a user turn contributes to session taint: its own level, or the window's if higher."""
    assessment, rules_level, _ = assess_text(text, "send")
    own = content_level(assessment.scores, assessment.markings, assessment.dual_purpose, get_policy())
    return Level.max(own, rules_level, window_level(prior_user_turns, text))


def compare(
    *,
    text: str,
    session_taint: Level,
    counsel_direction: bool,
    history_user_turns: list[str],
) -> list[Verdict]:
    """The same message judged against every destination, from one content assessment."""
    from app.destinations import all_destinations

    cfg = get_policy()
    assessment, rules_level, error = assess_text(text, "live")
    turns = history_user_turns[-cfg["session"]["context_window_turns"]:]
    win = window_level(turns, text)
    verdicts = []
    for dest in all_destinations().values():
        dest = with_counsel_direction(dest, counsel_direction)
        verdicts.append(decide(
            assessment=assessment, rules_level=rules_level, window_level=win, session_taint=session_taint,
            dest=dest, tier=tier_for(dest), cfg=cfg, detector_error=error, mode="live",
            gate_mode="full" if get_settings().llm_enabled else "rules_only",
        ))
    return verdicts


def evaluate(
    *,
    text: str,
    destination_id: str,
    session_taint: Level,
    counsel_direction: bool,
    history_user_turns: list[str],
    mode: Literal["live", "send", "export"],
) -> Verdict:
    cfg = get_policy()
    dest = with_counsel_direction(get_destination(destination_id), counsel_direction)
    tier = tier_for(dest)
    assessment, rules_level, error = assess_text(text, "live" if mode == "live" else "send")
    turns = history_user_turns[-cfg["session"]["context_window_turns"]:]
    verdict = decide(
        assessment=assessment,
        rules_level=rules_level,
        window_level=window_level(turns, text),
        session_taint=session_taint,
        dest=dest,
        tier=tier,
        cfg=cfg,
        detector_error=error,
        mode=mode,
        gate_mode="full" if get_settings().llm_enabled else "rules_only",
    )
    if verdict.light.value != "green":
        verdict.suggested_redaction = rules.suggest_redaction(text)
        verdict.redaction_useful = rules.redaction_is_useful(verdict.suggested_redaction)
    return verdict
