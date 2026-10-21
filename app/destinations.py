"""Destination profiles and their tier (CLAUDE.md §2, rulebook §4)."""

from __future__ import annotations

from app.config import get_destinations_raw
from app.models import Destination, Tier

PROTECTED_AUDIENCES = {"privileged_circle", "need_to_know_internal"}


LOCAL_PREFIX = "local:"


def load_destinations() -> dict[str, Destination]:
    """The configured destination profiles (fixed; used by evals and tests)."""
    return {d["id"]: Destination(**d) for d in get_destinations_raw()}


def local_destination(model: str) -> Destination:
    """A model running on this device through Ollama: nothing is sent to anyone (D-019)."""
    return Destination(
        id=f"{LOCAL_PREFIX}{model}", label=f"{model} · on this device", type="local", model=model,
        contractual_confidentiality=True, retention_days=0, audience="privileged_circle",
        counsel_direction=False, trains_on_inputs=False, provider_may_disclose=False,
    )


def all_destinations() -> dict[str, Destination]:
    """Configured profiles plus any local Ollama models that are installed right now."""
    from app.providers.ollama_provider import list_models

    out = dict(load_destinations())
    for m in list_models():
        d = local_destination(m["name"])
        out[d.id] = d
    return out


def get_destination(destination_id: str) -> Destination:
    if destination_id.startswith(LOCAL_PREFIX):
        return local_destination(destination_id[len(LOCAL_PREFIX):])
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
    # A local model discloses nothing to a third party (D-019; TODO(legal) confirm).
    if dest.type == "local":
        return Tier.protected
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
    if dest.type == "local":
        return "protected: the model runs on this device, so the content is not disclosed to anyone"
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
