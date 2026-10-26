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


def test_local_models_that_cannot_load_are_not_offered(monkeypatch):
    """A model this Ollama can't read would fail every chat, so it isn't offered (demo safety)."""
    import io
    import json
    import urllib.error

    from app.providers import ollama_provider as op

    tags = {"models": [{"name": "good:1b", "digest": "d1"}, {"name": "broken:20b", "digest": "d2"}]}

    def fake_urlopen(req, timeout=None):
        url = req if isinstance(req, str) else req.full_url
        if url.endswith("/api/tags"):
            return io.BytesIO(json.dumps(tags).encode())
        name = json.loads(req.data)["model"]
        if name == "broken:20b":
            raise urllib.error.HTTPError(url, 500, "read GGUF metadata", {}, None)
        resp = io.BytesIO(b"{}")
        resp.status = 200
        return resp

    monkeypatch.setattr(op.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")
    op._cache["at"] = 0.0
    op._loadable.clear()
    try:
        assert [m["name"] for m in op.list_models(0)] == ["good:1b"]
        assert op.unusable_models() == ["broken:20b"]
    finally:
        op._cache["at"] = 0.0
        op._loadable.clear()
