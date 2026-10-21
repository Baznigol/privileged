"""Destination profiles and their tier (CLAUDE.md §2, rulebook §4)."""

from __future__ import annotations

from app.config import get_destinations_raw
from app.models import Destination, Tier

PROTECTED_AUDIENCES = {"privileged_circle", "need_to_know_internal"}


def load_destinations() -> dict[str, Destination]:
    return {d["id"]: Destination(**d) for d in get_destinations_raw()}


def get_destination(destination_id: str) -> Destination:
    destinations = load_destinations()
    if destination_id not in destinations:
        raise KeyError(f"Unknown destination: {destination_id}")
    return destinations[destination_id]


def with_counsel_direction(dest: Destination, counsel_direction: bool) -> Destination:
    """A session-level counsel attestation (KV-01) sets counsel_direction on the destination."""
    if counsel_direction and not dest.counsel_direction:
        return dest.model_copy(update={"counsel_direction": True})
    return dest


def tier_for(dest: Destination) -> Tier:
    exposed = (
        dest.type == "consumer"
        or not dest.contractual_confidentiality
        or dest.provider_may_disclose
        or dest.audience == "external_third_parties"
        # Open Decision (D-004): a broad shared workspace counts as exposed.
        or (dest.type == "shared_workspace" and dest.audience == "broad_internal")
    )
    if exposed:
        return Tier.exposed
    if dest.counsel_direction and dest.audience in PROTECTED_AUDIENCES:
        return Tier.protected
    return Tier.partial


def tier_reason(dest: Destination) -> str:
    """Plain-English reason for tier_for(dest), for the reasoning trace."""
    tier = tier_for(dest)
    if tier == Tier.exposed:
        if dest.type == "consumer":
            why = "it is a consumer tool"
        elif not dest.contractual_confidentiality:
            why = "there is no contractual confidentiality"
        elif dest.provider_may_disclose:
            why = "the provider's terms allow disclosure to third parties"
        elif dest.audience == "external_third_parties":
            why = "outsiders can see it"
        else:
            why = "it is a shared workspace with a broad internal audience"
        return f"exposed, because {why}"
    if tier == Tier.protected:
        return "protected: enterprise terms, contractual confidentiality, documented counsel direction, limited audience"
    if not dest.counsel_direction:
        return "partial: enterprise terms with confidentiality, but no documented counsel direction"
    return "partial: enterprise terms, but the audience is broad"


def is_non_confidential_ai(dest: Destination) -> bool:
    """The WV-01 (Heppner) pattern: an AI platform without confidentiality, or whose terms allow disclosure."""
    return dest.type == "consumer" or not dest.contractual_confidentiality or dest.provider_may_disclose
