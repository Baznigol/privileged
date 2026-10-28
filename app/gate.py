"""Glue between detectors, destinations, session taint and the pure policy function."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Literal

from app.config import get_policy, get_settings
from app.destinations import get_destination, tier_for, with_counsel_direction
from app.detector import llm, rules
from app.models import ContentAssessment, ElementScores, Level, Verdict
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
        notes=rule_a.notes + llm_a.notes,
        evidence=rule_a.evidence + [e for e in llm_a.evidence if e not in rule_a.evidence],
        rationale=llm_a.rationale or rule_a.rationale,
        source="combined",
    )


@dataclass
class Assessed:
    """Everything the gate learned about one piece of text, before the destination."""

    assessment: ContentAssessment
    rules_level: Level            # the floor handed to policy.decide (lowered only by the bounded downgrade)
    original_rules_level: Level   # what the deterministic rules alone said
    error: bool = False
    runs: int = 0                 # model readings used
    agreement: bool | None = None  # did every reading reach the same level?
    model_note: str | None = None  # a bounded downgrade, in log-safe form (no content) for the privilege log

    @property
    def downgraded(self) -> bool:
        return self.rules_level.rank < self.original_rules_level.rank


def combine_runs(runs: list[ContentAssessment], cfg: dict) -> tuple[ContentAssessment, list[Level]]:
    """v2: several readings → one. Unanimous → the median reading; split → the cautious one."""
    levels = [content_level(r.scores, r.markings, r.dual_purpose, cfg) for r in runs]
    unanimous = len(set(levels)) == 1
    scores = [r.scores for r in runs]
    if unanimous:
        combined = ElementScores(
            ac01=median(s.ac01 for s in scores), ac02=median(s.ac02 for s in scores),
            ac03=median(s.ac03 for s in scores), wp01=median(s.wp01 for s in scores))
        majority = lambda flag: sum(getattr(r, flag) for r in runs) * 2 > len(runs)  # noqa: E731
        markings, dual, third = majority("markings"), majority("dual_purpose"), majority("third_party_present")
        notes = [f"All {len(runs)} model readings agree: {levels[0].value}."] if len(runs) > 1 else []
    else:
        combined = scores[0]
        for s in scores[1:]:
            combined = combined.merged_max(s)
        markings = any(r.markings for r in runs)
        dual = any(r.dual_purpose for r in runs)
        third = any(r.third_party_present for r in runs)
        notes = [f"The model readings disagreed ({', '.join(lv.value for lv in levels)}), so the most cautious reading is used."]
    evidence: list = []
    for r in runs:
        evidence += [e for e in r.evidence if e not in evidence]
    run_notes: list[str] = []
    for r in runs:
        run_notes += [n for n in r.notes if n not in run_notes]
    return ContentAssessment(
        scores=combined, markings=markings, dual_purpose=dual, third_party_present=third,
        evidence=evidence, notes=run_notes + notes, rationale=runs[0].rationale, source="llm",
    ), levels


def downgrade_reason(rule_a: ContentAssessment, rules_level: Level, runs: list[ContentAssessment],
                     levels: list[Level], mode: str, cfg: dict) -> tuple[str, str] | None:
    """v2 bounded downgrade: the model may lower possible → none, and nothing else.

    Allowed only at send time, when every reading (at least `min_runs`) says none and gives
    a reason, and the rules' "possible" rests on a weak counsel or litigation signal. Never
    when the rules see a label (MK-01) or mixed purposes (DP-01), which by policy get a
    human look (S-007, S-023), and never for "likely". TODO(legal): should a label on
    plainly non-legal content (offsite logistics) also be downgradable?
    """
    d = cfg["detector"].get("downgrade", {})
    likely = cfg["content_levels"]["likely"]
    s = rule_a.scores
    if not d.get("enabled", False) or mode != "send" or rules_level != Level.possible:
        return None
    if len(runs) < d.get("min_runs", 3) or any(lv != Level.none for lv in levels):
        return None
    if any(not r.rationale.strip() for r in runs):
        return None
    if s.ac01 >= likely["ac01_min"] or s.wp01 >= likely["wp01_min"]:
        return None
    if rule_a.markings or rule_a.dual_purpose:
        return None
    signals = ", ".join(f"{rid} {v:.2f}" for rid, v in (("AC-01", s.ac01), ("WP-01", s.wp01))
                        if v >= cfg["content_levels"]["possible"]["any_element_min"])
    trace = (f"The rules flagged this as possibly privileged ({signals}), but all {len(runs)} model readings agree "
             f"it is not: {runs[0].rationale.strip()} Bounded downgrade: possible → none (D-030).")
    # The privilege log never holds content, and a rationale can paraphrase it: log only the facts.
    log = f"possible → none: rules {signals}; {len(runs)}/{len(runs)} model readings none (D-030)"
    return trace, log


def assess_full(text: str, mode: Literal["live", "send"]) -> Assessed:
    cfg = get_policy()
    rule_a = rules.assess(text)
    rules_level = content_level(rule_a.scores, rule_a.markings, rule_a.dual_purpose, cfg)
    if not get_settings().llm_enabled:
        return Assessed(rule_a, rules_level, rules_level)
    det = cfg["detector"]
    # The model must not read our own redaction placeholders as signals either (D-015).
    text = rules.blank_placeholders(text)
    try:
        if det.get("algorithm", "v1") == "v1":
            return Assessed(_merge(rule_a, llm.assess(text, mode, version="v1")), rules_level, rules_level, runs=1)
        n = det.get("runs_send", 3) if mode == "send" else det.get("runs_live", 1)
        runs = llm.assess_runs(text, mode, n, version="v2")
    except llm.DetectorError:
        return Assessed(rule_a, rules_level, rules_level, error=True)

    model_a, levels = combine_runs(runs, cfg)
    agreement = len(set(levels)) == 1
    reason = downgrade_reason(rule_a, rules_level, runs, levels, mode, cfg)
    if reason is None:
        return Assessed(_merge(rule_a, model_a), rules_level, rules_level, runs=len(runs), agreement=agreement)
    # Downgraded: the model's reading replaces the rules' scores; facts from the roster and headers stay.
    downgraded = model_a.model_copy(update={
        "scores": model_a.scores.model_copy(update={"ac02": min(model_a.scores.ac02, rule_a.scores.ac02)}),
        "third_party_present": model_a.third_party_present or rule_a.third_party_present,
        "forwarded_outside": rule_a.forwarded_outside,
        "common_interest": rule_a.common_interest,
        "notes": rule_a.notes + model_a.notes + [reason[0]],
        "source": "combined",
    })
    return Assessed(downgraded, Level.none, rules_level, runs=len(runs), agreement=agreement, model_note=reason[1])


def assess_text(text: str, mode: Literal["live", "send"]) -> tuple[ContentAssessment, Level, bool]:
    """Returns (assessment, rules floor, detector_error)."""
    a = assess_full(text, mode)
    return a.assessment, a.rules_level, a.error


def _window(a: Assessed, history_user_turns: list[str], text: str) -> Level:
    """The split-message window, except that after a downgrade it must find something new:
    the window re-reads this same message with the rules, so it would undo the downgrade."""
    win = window_level(history_user_turns, text)
    if a.downgraded and win.rank <= a.original_rules_level.rank:
        return Level.none
    return win


def _annotate(verdict: Verdict, a: Assessed) -> Verdict:
    verdict.model_runs = a.runs
    verdict.model_agreement = a.agreement
    verdict.model_note = a.model_note
    return verdict


def window_level(history_user_turns: list[str], text: str) -> Level:
    """Rules-only assessment of recent user turns plus this message (split-message evasion, D-005)."""
    if not history_user_turns:
        return Level.none
    cfg = get_policy()
    a = rules.assess("\n".join(history_user_turns + [text]))
    return content_level(a.scores, a.markings, a.dual_purpose, cfg)


def turn_level(text: str, prior_user_turns: list[str]) -> Level:
    """Level a user turn contributes to session taint: its own level, or the window's if higher."""
    a = assess_full(text, "send")
    own = content_level(a.assessment.scores, a.assessment.markings, a.assessment.dual_purpose, get_policy())
    return Level.max(own, a.rules_level, _window(a, prior_user_turns, text))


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
    a = assess_full(text, "live")
    turns = history_user_turns[-cfg["session"]["context_window_turns"]:]
    win = _window(a, turns, text)
    verdicts = []
    for dest in all_destinations().values():
        dest = with_counsel_direction(dest, counsel_direction)
        verdicts.append(_annotate(decide(
            assessment=a.assessment, rules_level=a.rules_level, window_level=win, session_taint=session_taint,
            dest=dest, tier=tier_for(dest), cfg=cfg, detector_error=a.error, mode="live",
            gate_mode="full" if get_settings().llm_enabled else "rules_only",
        ), a))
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
    a = assess_full(text, "live" if mode == "live" else "send")
    turns = history_user_turns[-cfg["session"]["context_window_turns"]:]
    verdict = _annotate(decide(
        assessment=a.assessment,
        rules_level=a.rules_level,
        window_level=_window(a, turns, text),
        session_taint=session_taint,
        dest=dest,
        tier=tier,
        cfg=cfg,
        detector_error=a.error,
        mode=mode,
        gate_mode="full" if get_settings().llm_enabled else "rules_only",
    ), a)
    if verdict.light.value != "green":
        verdict.suggested_redaction = rules.suggest_redaction(text)
        verdict.redaction_useful = rules.redaction_is_useful(verdict.suggested_redaction)
    return verdict
