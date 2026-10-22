"""The light. A PURE function: (assessment, levels, destination, tier) -> Verdict.

No I/O, no LLM, no clock. Every matrix cell and fail-safe is unit-tested in
tests/test_policy.py. Changing anything here is a four-part change (CLAUDE.md).
"""

from __future__ import annotations

from typing import Any, Literal

from app.destinations import is_non_confidential_ai, tier_reason
from app.models import (
    ContentAssessment,
    Destination,
    ElementScores,
    Level,
    Light,
    RuleId,
    Tier,
    Verdict,
)


def content_level(
    scores: ElementScores, markings: bool, dual_purpose: bool, cfg: dict[str, Any]
) -> Level:
    """CLAUDE.md §1: none | possible | likely from element scores and flags."""
    likely = cfg["content_levels"]["likely"]
    if (
        scores.ac01 >= likely["ac01_min"]
        and scores.ac03 >= likely["ac03_min"]
        and scores.ac02 >= likely["ac02_min"]
    ) or scores.wp01 >= likely["wp01_min"]:
        return Level.likely

    possible = cfg["content_levels"]["possible"]
    floor = possible["any_element_min"]
    # A legal topic with no lawyer involved has no privileged communication to waive (D-013).
    elements = [scores.ac01, scores.wp01] + ([scores.ac03] if possible.get("legal_topic_alone_counts", False) else [])
    if max(elements) >= floor or markings or dual_purpose:
        return Level.possible
    return Level.none


def legal_topic_without_counsel(scores: ElementScores, cfg: dict[str, Any]) -> bool:
    floor = cfg["content_levels"]["possible"]["any_element_min"]
    return scores.ac03 >= floor and scores.ac01 < floor and scores.wp01 < floor


def content_level_reason(
    scores: ElementScores, markings: bool, dual_purpose: bool, cfg: dict[str, Any]
) -> str:
    """Why content_level() returned what it did, in plain English."""
    likely = cfg["content_levels"]["likely"]
    floor = cfg["content_levels"]["possible"]["any_element_min"]
    level = content_level(scores, markings, dual_purpose, cfg)
    if level == Level.likely:
        if scores.wp01 >= likely["wp01_min"]:
            return f"likely, because WP-01 {scores.wp01:.2f} ≥ {likely['wp01_min']} (work product)"
        return (
            f"likely, because AC-01 {scores.ac01:.2f} ≥ {likely['ac01_min']}, "
            f"AC-03 {scores.ac03:.2f} ≥ {likely['ac03_min']} and AC-02 {scores.ac02:.2f} ≥ {likely['ac02_min']}"
        )
    if level == Level.possible:
        reasons = [f"{k} {v:.2f} ≥ {floor}" for k, v in (("AC-01", scores.ac01), ("WP-01", scores.wp01)) if v >= floor]
        if markings:
            reasons.append("a privilege marking is present (MK-01)")
        if dual_purpose:
            reasons.append("business and legal purposes are mixed (DP-01)")
        held_back = ""
        if scores.ac01 >= likely["ac01_min"] and scores.ac03 >= likely["ac03_min"] and scores.ac02 < likely["ac02_min"]:
            held_back = f"; not likely because confidentiality AC-02 {scores.ac02:.2f} < {likely['ac02_min']}"
        return "possible, because " + ", ".join(reasons) + held_back
    if legal_topic_without_counsel(scores, cfg):
        return (f"none: it discusses a legal topic (AC-03 {scores.ac03:.2f}), but no lawyer is involved, "
                "so there is no privileged communication to waive")
    return f"none: no element reaches {floor}, and there are no markings or dual-purpose signals"


def matrix_light(level: Level, tier: Tier, cfg: dict[str, Any]) -> Light:
    return Light(cfg["matrix"][level.value][tier.value])


def _cited_rules(
    assessment: ContentAssessment,
    level: Level,
    raised_by_session: bool,
    dest: Destination,
    tier: Tier,
    cfg: dict[str, Any],
) -> list[RuleId]:
    s = assessment.scores
    floor = cfg["content_levels"]["possible"]["any_element_min"]
    rules: list[RuleId] = []
    if s.ac01 >= floor:
        rules.append("AC-01")
    if level != Level.none and (s.ac01 >= floor or s.ac03 >= floor):
        rules.append("AC-02")
    if s.ac03 >= floor and level != Level.none:
        rules.append("AC-03")
    if s.wp01 >= floor:
        rules.append("WP-01")
    if assessment.markings:
        rules.append("MK-01")
    if assessment.dual_purpose:
        rules.append("DP-01")
    if assessment.common_interest and level != Level.none:
        rules.append("CI-01")
    if raised_by_session:
        rules.append("TT-01")
    if level != Level.none:
        if tier == Tier.exposed and is_non_confidential_ai(dest):
            rules.append("WV-01")
        if assessment.third_party_present or dest.audience in ("broad_internal", "external_third_parties"):
            rules.append("WV-02")
        if tier in (Tier.protected, Tier.partial):
            rules.append("KV-01")
    return rules


def _explain(
    light: Light, level: Level, dest: Destination, tier: Tier, rules: list[RuleId], detector_error: bool,
    no_counsel_legal_topic: bool = False,
) -> str:
    """At most three sentences, citing rule IDs."""
    if detector_error:
        return (
            "The privilege check could not be completed, so this content could not be verified. "
            "It is held for review rather than sent (fail-safe)."
        )
    if level == Level.none and no_counsel_legal_topic:
        return ("This is a legal question, but no lawyer is involved, so there is no privileged communication to waive. "
                "Clear to send; for advice you can rely on, ask counsel.")
    content_rules = [r for r in rules if r in ("AC-01", "AC-03", "WP-01", "MK-01", "DP-01", "TT-01")]
    first = {
        Level.none: "No sign of privileged legal advice or work product was found.",
        Level.possible: f"This content may be privileged ({', '.join(content_rules) or 'weak signals'}).",
        Level.likely: f"This content is likely privileged ({', '.join(content_rules)}).",
    }[level]
    second = f"Destination \"{dest.label}\" is {tier.value}."
    if light == Light.red:
        third = "Sending it risks waiving privilege (WV-01), so it is blocked until redacted or moved to a protected workspace."
        if "WV-01" not in rules:
            third = "Sharing it this widely risks waiving privilege (WV-02), so it is blocked until redacted."
    elif light == Light.yellow:
        third = "Review it before it is sent; whatever you choose is recorded in the privilege log."
        if "MK-01" in rules and level == Level.possible and len(content_rules) == 1:
            third = "A privilege label alone does not make content privileged (MK-01), but a person should check."
    else:
        third = (
            "Counsel direction is documented, which supports protection, though that theory is untested for AI (KV-01)."
            if level != Level.none and tier == Tier.protected
            else "Clear to send."
        )
    return " ".join([first, second, third])


def decide(
    *,
    assessment: ContentAssessment,
    rules_level: Level,
    window_level: Level,
    session_taint: Level,
    dest: Destination,
    tier: Tier,
    cfg: dict[str, Any],
    detector_error: bool = False,
    mode: Literal["live", "send", "export"] = "send",
    gate_mode: Literal["full", "rules_only"] = "rules_only",
) -> Verdict:
    s = assessment.scores
    trace = [
        f"Scores ({assessment.source}): AC-01 {s.ac01:.2f} · AC-02 {s.ac02:.2f} · AC-03 {s.ac03:.2f} · WP-01 {s.wp01:.2f}.",
        *assessment.notes,
        "This message alone is " + content_level_reason(s, assessment.markings, assessment.dual_purpose, cfg) + ".",
    ]
    assessed = content_level(s, assessment.markings, assessment.dual_purpose, cfg)
    # The model can raise the deterministic level but never lower it.
    if rules_level.rank > assessed.rank:
        trace.append(f"The deterministic rules say {rules_level.value}; the model may raise that level but never lower it.")
    assessed = Level.max(assessed, rules_level)
    # TT-01: the rolling window catches split-message evasion, and session taint applies
    # because the whole conversation (not just this message) reaches the destination.
    level = Level.max(assessed, window_level, session_taint)
    raised_by_session = level.rank > assessed.rank
    if window_level.rank > assessed.rank:
        trace.append(f"Read together with the recent messages in this chat, the content is {window_level.value} (TT-01, split-message check).")
    if session_taint.rank > assessed.rank:
        trace.append(f"The session is already tainted at {session_taint.value}, and the whole conversation goes to the destination, so the level rises to {level.value} (TT-01).")
    elif not raised_by_session:
        trace.append(f"Session taint ({session_taint.value}) does not raise it. Level: {level.value}.")

    trace.append(f"Destination \"{dest.label}\" is {tier_reason(dest)}.")
    light = matrix_light(level, tier, cfg)
    trace.append(f"Decision matrix: {level.value} × {tier.value} → {light.value.capitalize()}.")

    # Fail-safe: a detector error is never Green.
    if detector_error and light == Light.green:
        light = Light.yellow
        trace.append("Fail-safe: the privilege check failed, so the light cannot be Green → Yellow.")
    # Fail-safe: never Green when deterministic rules alone say "likely" (outside a protected destination).
    if rules_level == Level.likely and light == Light.green and tier != Tier.protected:
        light = Light.yellow
        trace.append("Fail-safe: deterministic rules say likely, so the light cannot be Green → Yellow.")

    rules = _cited_rules(assessment, level, raised_by_session, dest, tier, cfg)
    return Verdict(
        trace=trace,
        light=light,
        privilege_level=level,
        destination_tier=tier,
        destination_id=dest.id,
        element_scores={"AC-01": s.ac01, "AC-02": s.ac02, "AC-03": s.ac03, "WP-01": s.wp01},
        rule_ids=rules,
        evidence_spans=assessment.evidence,
        explanation=_explain(light, level, dest, tier, rules, detector_error,
                             no_counsel_legal_topic=legal_topic_without_counsel(s, cfg)),
        required_action={Light.green: "none", Light.yellow: "attest_or_redact", Light.red: "blocked"}[light],
        session_taint=session_taint,
        content_level=assessed,
        detector_error=detector_error,
        mode=mode,
        gate_mode=gate_mode,
    )
