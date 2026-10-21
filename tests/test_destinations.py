from app.destinations import load_destinations, tier_for, with_counsel_direction
from app.models import Tier

DESTS = load_destinations()


def test_shipped_profiles_have_expected_tiers():
    assert tier_for(DESTS["consumer_sim"]) == Tier.exposed
    assert tier_for(DESTS["enterprise_no_counsel"]) == Tier.partial
    assert tier_for(DESTS["counsel_workspace"]) == Tier.protected
    assert tier_for(DESTS["team_shared_space"]) == Tier.exposed


def test_attestation_upgrades_enterprise_to_protected():
    assert tier_for(with_counsel_direction(DESTS["enterprise_no_counsel"], True)) == Tier.protected


def test_attestation_cannot_rescue_consumer_tool():
    assert tier_for(with_counsel_direction(DESTS["consumer_sim"], True)) == Tier.exposed


def test_provider_disclosure_right_makes_exposed():
    d = DESTS["counsel_workspace"].model_copy(update={"provider_may_disclose": True})
    assert tier_for(d) == Tier.exposed


def test_broad_internal_enterprise_is_partial_even_with_counsel():
    d = DESTS["counsel_workspace"].model_copy(update={"audience": "broad_internal"})
    assert tier_for(d) == Tier.partial
