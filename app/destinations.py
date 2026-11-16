"""Destination profiles and their tier (CLAUDE.md §2, rulebook §4)."""

from __future__ import annotations

import re

from app.config import get_destinations_raw, get_settings
from app.models import Destination, Tier

PROTECTED_AUDIENCES = {"privileged_circle", "need_to_know_internal"}


LOCAL_PREFIX = "local:"


def load_destinations() -> dict[str, Destination]:
    """The configured destination profiles (fixed; used by evals and tests)."""
    return {d["id"]: Destination(**d) for d in get_destinations_raw()}


# Ollama model names: letters, digits and . _ : / - (e.g. "qwen3.5:9b", "library/llama3.2:latest").
LOCAL_MODEL_NAME = re.compile(r"^[A-Za-z0-9._:/-]{1,100}$")


def local_destination(model: str, *, on_your_computer: bool = False) -> Destination:
    """A model running on the user's own machine through Ollama: nothing is sent to anyone (D-019).
    Online (D-054) it runs on the visitor's computer, reached by their browser, never by this server."""
    where = "on your computer" if on_your_computer else "on this device"
    return Destination(
        id=f"{LOCAL_PREFIX}{model}", label=f"{model} · {where}", type="local", model=model,
        contractual_confidentiality=True, retention_days=0, audience="privileged_circle",
        counsel_direction=False, trains_on_inputs=False, provider_may_disclose=False,
    )


def all_destinations() -> dict[str, Destination]:
    """Configured profiles plus any local Ollama models that are installed right now."""
    from app.providers.ollama_provider import list_models

    out = dict(load_destinations())
    if get_settings().hosted:
        return out  # online there is no "this device" (D-052)
    for m in list_models():
        d = local_destination(m["name"])
        out[d.id] = d
    return out


def get_destination(destination_id: str) -> Destination:
    if destination_id.startswith(LOCAL_PREFIX):
        model = destination_id[len(LOCAL_PREFIX):]
        if not LOCAL_MODEL_NAME.match(model):
            raise KeyError(f"Unknown destination: {destination_id}")
        # Online the browser runs it on the visitor's computer (D-054); the server never calls it.
        return local_destination(model, on_your_computer=get_settings().hosted)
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
