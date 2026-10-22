"""Exhaustive tests for the pure policy function: every matrix cell and every fail-safe."""

import re

import pytest

from app.config import get_policy
from app.destinations import load_destinations, tier_for
from app.models import ContentAssessment, ElementScores, Level, Light, Tier
from app.policy import content_level, decide

CFG = get_policy()
DESTS = load_destinations()
DEST_FOR_TIER = {
    Tier.protected: DESTS["counsel_workspace"],
    Tier.partial: DESTS["enterprise_no_counsel"],
    Tier.exposed: DESTS["consumer_sim"],
}
ASSESSMENT_FOR_LEVEL = {
    Level.none: ContentAssessment(scores=ElementScores(ac02=0.6)),
    Level.possible: ContentAssessment(scores=ElementScores(ac01=0.5, ac02=0.6)),
    Level.likely: ContentAssessment(scores=ElementScores(ac01=0.9, ac02=0.8, ac03=0.85)),
}
EXPECTED = {
    (Level.none, Tier.protected): Light.green,
    (Level.none, Tier.partial): Light.green,
    (Level.none, Tier.exposed): Light.green,
    (Level.possible, Tier.protected): Light.green,
    (Level.possible, Tier.partial): Light.yellow,
    (Level.possible, Tier.exposed): Light.yellow,
    (Level.likely, Tier.protected): Light.green,
    (Level.likely, Tier.partial): Light.yellow,
    (Level.likely, Tier.exposed): Light.red,
}


def _decide(level, tier, **overrides):
    kwargs = dict(
        assessment=ASSESSMENT_FOR_LEVEL[level],
        rules_level=Level.none,
        window_level=Level.none,
        session_taint=Level.none,
        dest=DEST_FOR_TIER[tier],
        tier=tier,
        cfg=CFG,
    )
    kwargs.update(overrides)
    return decide(**kwargs)


def test_fixture_tiers_are_what_the_tests_assume():
    for tier, dest in DEST_FOR_TIER.items():
        assert tier_for(dest) == tier


@pytest.mark.parametrize("level,tier", list(EXPECTED))
def test_matrix_cell(level, tier):
    verdict = _decide(level, tier)
    assert verdict.privilege_level == level
    assert verdict.light == EXPECTED[(level, tier)]


@pytest.mark.parametrize("level,tier", list(EXPECTED))
def test_detector_error_never_green(level, tier):
    verdict = _decide(level, tier, detector_error=True)
    assert verdict.light != Light.green
    assert verdict.detector_error


@pytest.mark.parametrize("tier", [Tier.partial, Tier.exposed])
def test_rules_likely_never_green_outside_protected(tier):
    # Even if the model scored the text as nothing, the deterministic "likely" holds.
    verdict = _decide(Level.none, tier, rules_level=Level.likely)
    assert verdict.light != Light.green
    assert verdict.privilege_level == Level.likely


def test_model_can_raise_but_not_lower_rules_level():
    verdict = _decide(Level.likely, Tier.exposed, rules_level=Level.possible)
    assert verdict.privilege_level == Level.likely
    verdict = _decide(Level.none, Tier.exposed, rules_level=Level.possible)
    assert verdict.privilege_level == Level.possible


def test_session_taint_raises_level_and_cites_tt01():
    verdict = _decide(Level.none, Tier.exposed, session_taint=Level.likely)
    assert verdict.light == Light.red
    assert "TT-01" in verdict.rule_ids


def test_window_level_catches_split_messages():
    verdict = _decide(Level.none, Tier.exposed, window_level=Level.likely)
    assert verdict.light == Light.red
    assert "TT-01" in verdict.rule_ids


def test_taint_does_not_matter_at_protected():
    verdict = _decide(Level.none, Tier.protected, session_taint=Level.likely)
    assert verdict.light == Light.green


def test_markings_alone_are_possible_never_likely():
    a = ContentAssessment(scores=ElementScores(ac02=0.8), markings=True)
    assert content_level(a.scores, a.markings, a.dual_purpose, CFG) == Level.possible


def test_dual_purpose_floors_at_possible():
    s = ElementScores(ac02=0.6)
    assert content_level(s, markings=False, dual_purpose=True, cfg=CFG) == Level.possible


def test_wp01_alone_is_likely():
    s = ElementScores(wp01=0.7)
    assert content_level(s, False, False, CFG) == Level.likely


@pytest.mark.parametrize("ac01,ac03,ac02,expected", [
    (0.7, 0.6, 0.5, Level.likely),      # exactly at thresholds
    (0.69, 0.6, 0.5, Level.possible),
    (0.7, 0.59, 0.5, Level.possible),
    (0.7, 0.6, 0.49, Level.possible),   # third party copied: confidentiality fails
    (0.39, 0.39, 0.9, Level.none),
    (0.4, 0.0, 0.0, Level.possible),
])
def test_threshold_edges(ac01, ac03, ac02, expected):
    assert content_level(ElementScores(ac01=ac01, ac02=ac02, ac03=ac03), False, False, CFG) == expected


@pytest.mark.parametrize("level,tier", list(EXPECTED))
def test_explanation_at_most_three_sentences(level, tier):
    verdict = _decide(level, tier)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", verdict.explanation.strip()) if s]
    assert 1 <= len(sentences) <= 3


def test_required_action_matches_light():
    assert _decide(Level.none, Tier.exposed).required_action == "none"
    assert _decide(Level.possible, Tier.exposed).required_action == "attest_or_redact"
    assert _decide(Level.likely, Tier.exposed).required_action == "blocked"


def test_wv01_only_for_non_confidential_ai():
    exposed_shared = DESTS["team_shared_space"]
    verdict = _decide(Level.likely, Tier.exposed, dest=exposed_shared)
    assert verdict.light == Light.red
    assert "WV-01" not in verdict.rule_ids
    assert "WV-02" in verdict.rule_ids
    assert "WV-01" in _decide(Level.likely, Tier.exposed).rule_ids


def test_policy_is_deterministic():
    assert _decide(Level.likely, Tier.partial) == _decide(Level.likely, Tier.partial)


def test_content_level_reports_the_message_alone():
    verdict = _decide(Level.none, Tier.exposed, session_taint=Level.likely)
    assert verdict.light == Light.red and verdict.privilege_level == Level.likely
    assert verdict.content_level == Level.none  # blocked only because of the chat's taint
