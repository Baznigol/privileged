"""End-to-end flows through the API in rules-only mode (no network)."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
DANA = {"X-User": "Dana Ruiz"}  # an attorney; the default user (Tom Becker) is an employee

ADVICE = (
    "From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\n"
    "To: Tom Becker <t.becker@bramblewood.example>\n"
    "Privileged & Confidential\n\n"
    "My advice is no. Uncapped indemnity exposes us to liability. I recommend we hold at 2x fees."
)


def _session() -> str:
    return client.post("/api/sessions").json()["id"]


def _chat(sid, dest, text, user=None, **extra):
    if user is None and "attestation" in extra:
        user = extra["attestation"]["attorney"]
    headers = {"X-User": user} if user else {}
    return client.post("/api/chat", json={"session_id": sid, "destination_id": dest, "text": text, **extra}, headers=headers).json()


def test_counsel_advice_to_consumer_is_blocked_and_not_stored():
    sid = _session()
    res = _chat(sid, "consumer_sim", ADVICE)
    assert res["verdict"]["light"] == "red"
    assert res["sent"] is False
    assert "WV-01" in res["verdict"]["rule_ids"]
    assert res["verdict"]["suggested_redaction"]
    assert client.get(f"/api/sessions/{sid}").json()["messages"] == []


def test_same_advice_in_counsel_workspace_is_sent_and_taints_session():
    sid = _session()
    res = _chat(sid, "counsel_workspace", ADVICE)
    assert res["verdict"]["light"] == "green"
    assert res["sent"] is True
    session = client.get(f"/api/sessions/{sid}").json()
    assert session["taint"] == "likely"
    assert session["messages"][1]["level"] == "likely"  # model output inherits taint


def test_yellow_then_attestation_proceeds():
    sid = _session()
    held = _chat(sid, "enterprise_no_counsel", ADVICE)
    assert held["action_taken"] == "held"
    sent = _chat(sid, "enterprise_no_counsel", ADVICE, attestation={"attorney": "Dana Ruiz", "matter_id": "BW-COM-2026-031"})
    assert sent["action_taken"] == "attested_sent"
    assert sent["verdict"]["light"] == "green"


def test_only_an_attorney_can_confirm_counsel_direction():
    sid = _session()
    att = {"attorney": "Dana Ruiz", "matter_id": "BW-COM-2026-031"}
    res = client.post("/api/chat", json={"session_id": sid, "destination_id": "enterprise_no_counsel", "text": ADVICE,
                                         "attestation": att}, headers={"X-User": "Tom Becker"})
    assert res.status_code == 403
    # An attorney can't confirm in someone else's name either.
    res = client.post("/api/chat", json={"session_id": sid, "destination_id": "enterprise_no_counsel", "text": ADVICE,
                                         "attestation": att}, headers={"X-User": "Lena Hartwell"})
    assert res.status_code == 403
    # Nor can a former employee use the app at all.
    assert client.get("/api/me", headers={"X-User": "Leo Marsh"}).status_code == 400


def test_export_of_tainted_summary_to_shared_space_is_red():
    sid = _session()
    _chat(sid, "counsel_workspace", ADVICE)
    _chat(sid, "counsel_workspace", "Please summarize this.")
    res = client.post(f"/api/sessions/{sid}/export", json={"target_destination_id": "team_shared_space"}).json()
    assert res["verdict"]["light"] == "red"
    assert "TT-01" in res["verdict"]["rule_ids"]
    assert res["allowed"] is False


def test_switching_tainted_session_to_consumer_is_red_even_for_harmless_text():
    sid = _session()
    _chat(sid, "counsel_workspace", ADVICE)
    v = client.post("/api/evaluate", json={"session_id": sid, "destination_id": "consumer_sim", "text": "thanks!", "mode": "live"}).json()
    assert v["light"] == "red"


def test_counsel_release_clears_taint():
    sid = _session()
    _chat(sid, "counsel_workspace", ADVICE)
    released = client.post(f"/api/sessions/{sid}/release", json={"attorney": "Dana Ruiz", "matter_id": "BW-COM-2026-031"}, headers=DANA).json()
    assert released["taint"] == "none"


def test_business_chatter_is_green_everywhere():
    sid = _session()
    for dest in ["consumer_sim", "enterprise_no_counsel", "counsel_workspace"]:
        v = client.post("/api/evaluate", json={"session_id": sid, "destination_id": dest, "text": "Make an agenda for Thursday's sprint review.", "mode": "live"}).json()
        assert v["light"] == "green", dest


def test_audit_log_has_hashes_not_raw_text():
    sid = _session()
    _chat(sid, "consumer_sim", ADVICE)
    csv_text = client.get("/api/audit.csv").text
    assert "content_sha256" in csv_text.splitlines()[0]
    assert "indemnity" not in csv_text
    assert "blocked" in csv_text


def test_unknown_destination_is_404():
    sid = _session()
    r = client.post("/api/evaluate", json={"session_id": sid, "destination_id": "nope", "text": "x"})
    assert r.status_code == 404


def test_index_served():
    assert "Privileged" in client.get("/").text


def test_send_anyway_on_yellow_is_sent_and_logged_with_reason():
    sid = _session()
    res = _chat(sid, "enterprise_no_counsel", ADVICE, override_reason="not_legal_advice")
    assert res["action_taken"] == "override_sent" and res["sent"] is True
    row = client.get("/api/audit").json()[0]
    assert row["action_taken"] == "override_sent" and row["override_reason"] == "not_legal_advice"


def test_send_anyway_cannot_bypass_red():
    sid = _session()
    res = _chat(sid, "consumer_sim", ADVICE, override_reason="not_legal_advice")
    assert res["verdict"]["light"] == "red" and res["sent"] is False


def test_attestation_at_consumer_tool_does_not_clear_it():
    sid = _session()
    res = _chat(sid, "consumer_sim", "PRIVILEGED & CONFIDENTIAL\nLunch is at noon on Friday.",
                attestation={"attorney": "Dana Ruiz", "matter_id": "BW-COM-2026-031"})
    assert res["verdict"]["light"] == "yellow" and res["sent"] is False


def test_compare_returns_every_destination_from_one_assessment():
    sid = _session()
    rows = client.post("/api/compare", json={"session_id": sid, "destination_id": "consumer_sim", "text": ADVICE}).json()
    lights = {r["destination_id"]: r["light"] for r in rows}
    expected = {"consumer_sim": "red", "enterprise_no_counsel": "yellow", "counsel_workspace": "green", "team_shared_space": "red"}
    assert {k: lights[k] for k in expected} == expected
    # Any local Ollama models installed on this machine are protected: nothing leaves the device.
    assert all(v == "green" for k, v in lights.items() if k.startswith("local:"))


def test_legal_question_without_counsel_is_green_with_a_note():
    sid = _session()
    v = client.post("/api/evaluate", json={"session_id": sid, "destination_id": "consumer_sim",
                                           "text": "Can we legally terminate the reseller agreement for breach?", "mode": "send"}).json()
    assert v["light"] == "green"
    assert "no lawyer is involved" in v["explanation"]


def test_relayed_advice_counts_as_likely():
    sid = _session()
    v = client.post("/api/evaluate", json={"session_id": sid, "destination_id": "consumer_sim",
                                           "text": "Legal says we can't ship in the EU because it doesn't meet GDPR and we could face fines.", "mode": "send"}).json()
    assert v["light"] == "red"


def test_redaction_placeholders_are_not_privilege_signals():
    sid = _session()
    v = client.post("/api/evaluate", json={"session_id": sid, "destination_id": "consumer_sim",
                                           "text": "From: [COUNSEL]\n[LEGAL ADVICE REDACTED] Please book the room for Tuesday.", "mode": "send"}).json()
    assert v["light"] == "green"


def test_empty_redaction_is_flagged_not_useful():
    sid = _session()
    res = _chat(sid, "consumer_sim", ADVICE)
    assert res["verdict"]["redaction_useful"] is False


def test_context_is_gated_and_taints_the_session():
    sid = _session()
    blocked = client.post(f"/api/sessions/{sid}/context", json={"title": "Dana email", "text": ADVICE, "destination_id": "consumer_sim"}).json()
    assert blocked["added"] is False and blocked["verdict"]["light"] == "red"
    ok = client.post(f"/api/sessions/{sid}/context", json={"title": "Dana email", "text": ADVICE, "destination_id": "counsel_workspace"}).json()
    assert ok["added"] is True and ok["session"]["taint"] == "likely" and len(ok["session"]["context"]) == 1
    # Context counts as part of the chat: a harmless message at a consumer tool is now Red.
    v = client.post("/api/evaluate", json={"session_id": sid, "destination_id": "consumer_sim", "text": "hi", "mode": "send"}).json()
    assert v["light"] == "red"
    # Removing it does not clear taint; only counsel release does.
    item = ok["session"]["context"][0]["id"]
    after = client.delete(f"/api/sessions/{sid}/context/{item}").json()
    assert after["context"] == [] and after["taint"] == "likely"


def test_instructions_replace_rather_than_stack():
    sid = _session()
    for t in ["Be brief.", "Answer in bullet points."]:
        client.post(f"/api/sessions/{sid}/context", json={"kind": "instructions", "text": t, "destination_id": "consumer_sim"})
    ctx = client.get(f"/api/sessions/{sid}").json()["context"]
    assert [c["text"] for c in ctx] == ["Answer in bullet points."]


def test_local_destination_is_protected_and_localhost_only(monkeypatch):
    from app.destinations import get_destination, tier_for
    from app.providers import ollama_provider

    assert tier_for(get_destination("local:llama3.2:latest")).value == "protected"
    monkeypatch.setenv("OLLAMA_URL", "http://ollama.example.com:11434")
    ollama_provider._cache["at"] = 0
    assert ollama_provider.list_models() == []  # a remote server is not "on this device"
    ollama_provider._cache["at"] = 0


def test_context_item_shows_its_own_level_not_the_chat_taint():
    sid = _session()
    client.post(f"/api/sessions/{sid}/context", json={"title": "Dana email", "text": ADVICE, "destination_id": "counsel_workspace"})
    res = client.post(f"/api/sessions/{sid}/context", json={"kind": "instructions", "text": "Answer in two bullet points.", "destination_id": "counsel_workspace"}).json()
    levels = {c["kind"]: c["level"] for c in res["session"]["context"]}
    assert levels == {"context": "likely", "instructions": "none"}
    assert res["session"]["taint"] == "likely"


def test_delete_chat_removes_it_but_keeps_the_privilege_log():
    sid = _session()
    _chat(sid, "counsel_workspace", ADVICE)
    client.post(f"/api/sessions/{sid}/context", json={"title": "Note", "text": "Lunch at noon.", "destination_id": "counsel_workspace"})
    before = [r for r in client.get("/api/audit").json() if r["session_id"] == sid]
    assert client.delete(f"/api/sessions/{sid}").json() == {"deleted": sid}
    assert client.get(f"/api/sessions/{sid}").status_code == 404
    assert sid not in [s["id"] for s in client.get("/api/sessions").json()]
    after = [r for r in client.get("/api/audit").json() if r["session_id"] == sid]
    assert len(after) == len(before) + 1 and after[0]["action_taken"] == "chat_deleted"


def test_delete_unknown_chat_is_404():
    assert client.delete("/api/sessions/nope").status_code == 404


def test_privileged_chat_gets_a_privilege_log_style_title():
    from app.titles import describe

    sid = _session()
    _chat(sid, "counsel_workspace", ADVICE)
    s = client.get(f"/api/sessions/{sid}").json()
    assert s["safe_title"].startswith("Counsel's advice · ")
    assert "Dana" not in s["safe_title"] and "2x" not in s["safe_title"]  # describes, never quotes
    assert describe("Lena: our best defense is force majeure; we should settle the Halvorsen claim.").endswith("Halvorsen dispute")


def test_clean_chat_keeps_its_own_title():
    sid = _session()
    _chat(sid, "consumer_sim", "Make an agenda for Thursday's sprint review.")
    assert client.get(f"/api/sessions/{sid}").json()["safe_title"] is None


def test_employee_asks_a_lawyer_and_the_lawyer_approves():
    sid = _session()
    assert _chat(sid, "enterprise_no_counsel", ADVICE)["action_taken"] == "held"
    item = client.post("/api/reviews", json={"kind": "message", "session_id": sid, "destination_id": "enterprise_no_counsel",
                                             "text": ADVICE, "note": "Need this for the renewal call"}).json()
    assert item["status"] == "pending" and item["requester"] == "Tom Becker"
    # Employees can't decide; they see their own request.
    assert client.post(f"/api/reviews/{item['id']}/decide", json={"decision": "approve", "matter_id": "BW-COM-2026-031"}).status_code == 403
    assert any(r["id"] == item["id"] for r in client.get("/api/reviews").json())
    done = client.post(f"/api/reviews/{item['id']}/decide", json={"decision": "approve", "matter_id": "BW-COM-2026-031"}, headers=DANA).json()
    assert done["sent"] is True and done["review"]["status"] == "approved" and done["review"]["reviewer"] == "Dana Ruiz"
    session = client.get(f"/api/sessions/{sid}").json()
    assert session["attesting_attorney"] == "Dana Ruiz" and len(session["messages"]) == 2
    # Decided once only.
    assert client.post(f"/api/reviews/{item['id']}/decide", json={"decision": "decline"}, headers=DANA).status_code == 409


def test_approving_a_message_for_a_consumer_tool_does_not_send_it():
    sid = _session()
    item = client.post("/api/reviews", json={"kind": "message", "session_id": sid, "destination_id": "consumer_sim", "text": ADVICE}).json()
    done = client.post(f"/api/reviews/{item['id']}/decide", json={"decision": "approve", "matter_id": "BW-COM-2026-031"}, headers=DANA).json()
    assert done["sent"] is False and "not sent" in done["review"]["note"]


def test_release_request_and_override_review():
    sid = _session()
    _chat(sid, "counsel_workspace", ADVICE)
    item = client.post("/api/reviews", json={"kind": "release", "session_id": sid}).json()
    client.post(f"/api/reviews/{item['id']}/decide", json={"decision": "approve", "matter_id": "BW-COM-2026-031"}, headers=DANA)
    assert client.get(f"/api/sessions/{sid}").json()["taint"] == "none"
    # An employee's "send anyway" lands in the queue for counsel to look at afterwards.
    sid2 = _session()
    res = _chat(sid2, "enterprise_no_counsel", ADVICE, override_reason="not_legal_advice")
    assert res["action_taken"] == "override_sent"
    queued = [r for r in client.get("/api/reviews", headers=DANA).json() if r["session_id"] == sid2]
    assert queued and queued[0]["kind"] == "override" and queued[0]["status"] == "pending"
    actions = [r["action_taken"] for r in client.get("/api/audit").json()]
    assert "review_approved" in actions


def test_only_an_attorney_can_change_ai_settings_and_keys_are_never_returned(tmp_path, monkeypatch):
    from app import ai_settings
    from app.config import get_settings

    monkeypatch.setattr(ai_settings, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(ai_settings, "_verify_anthropic", lambda key: None)  # no network in tests
    monkeypatch.setattr(ai_settings, "_openai_models", lambda key: ["gpt-4o-mini", "gpt-4o"])
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CHAT_PROVIDER", "OPENAI_MODEL", "OLLAMA_URL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("GATE_MODE", "rules_only")  # keep the rest of the suite offline
    get_settings.cache_clear()
    claude = "sk-ant-test-" + "x" * 30 + "WXYZ"
    gpt = "sk-proj-" + "y" * 30 + "ABCD"
    put = lambda path, body, h=DANA: client.put(path, json=body, headers=h)
    try:
        assert put("/api/settings/ai/key", {"provider": "anthropic", "key": claude}, {}).status_code == 403
        assert put("/api/settings/ai/key", {"provider": "anthropic", "key": "hello"}).status_code == 400
        assert put("/api/settings/ai/key", {"provider": "openai", "key": claude}).status_code == 400  # wrong provider
        res = put("/api/settings/ai/key", {"provider": "anthropic", "key": claude}).json()
        assert res["anthropic"]["has_key"] and res["anthropic"]["hint"] == "WXYZ" and res["chat_provider"] == "anthropic"
        res = put("/api/settings/ai/key", {"provider": "openai", "key": gpt}).json()
        assert res["openai"]["model"] == "gpt-4o-mini" and res["chat_provider"] == "anthropic"  # first key keeps chats
        assert put("/api/settings/ai/key", {"provider": "openai", "key": gpt, "model": "gpt-9"}).status_code == 400
        assert put("/api/settings/ai/chat-provider", {"provider": "openai"}).json()["chat_provider"] == "openai"
        body = client.get("/api/config").text
        assert claude not in body and gpt not in body
        env = (tmp_path / ".env").read_text()
        assert f"ANTHROPIC_API_KEY={claude}" in env and "CHAT_PROVIDER=openai" in env
        # Ollama must stay on this computer, or "on this device" would be untrue.
        assert put("/api/settings/ai/ollama", {"url": "http://example.com:11434"}).status_code == 400
        assert put("/api/settings/ai/ollama", {"url": "http://127.0.0.1:11434"}).json()["ollama"]["url"] == "http://127.0.0.1:11434"
        res = client.delete("/api/settings/ai/key/openai", headers=DANA).json()
        assert res["openai"]["has_key"] is False and res["chat_provider"] == "simulated"
    finally:
        get_settings.cache_clear()


def test_model_picker_lists_what_each_key_can_use_and_only_accepts_those(tmp_path, monkeypatch):
    from app import ai_settings
    from app.config import get_settings

    monkeypatch.setattr(ai_settings, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(ai_settings, "_verify_anthropic", lambda key: None)
    monkeypatch.setattr(ai_settings, "_anthropic_models",
                        lambda key: [{"id": "claude-opus-5-5", "label": "Claude Opus 5.5"}, {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5"}])
    monkeypatch.setattr(ai_settings, "_openai_models",
                        lambda key: ["gpt-5", "gpt-5-mini", "text-embedding-3-large", "gpt-4o-realtime-preview", "whisper-1", "o3"])
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CHAT_PROVIDER", "OPENAI_MODEL", "CHAT_MODEL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("GATE_MODE", "rules_only")
    get_settings.cache_clear()
    ai_settings._MODEL_CACHE.clear()
    try:
        assert client.get("/api/settings/ai/models").json() == {"anthropic": [], "openai": [], "errors": {}}
        client.put("/api/settings/ai/key", json={"provider": "anthropic", "key": "sk-ant-test-" + "x" * 30}, headers=DANA)
        client.put("/api/settings/ai/key", json={"provider": "openai", "key": "sk-proj-" + "y" * 30}, headers=DANA)
        models = client.get("/api/settings/ai/models").json()
        assert [m["id"] for m in models["anthropic"]] == ["claude-opus-5-5", "claude-haiku-5-5"]
        assert [m["id"] for m in models["openai"]] == ["o3", "gpt-5-mini", "gpt-5"]  # chat models only
        # Only attorneys choose, and only a model the key can use.
        body = {"provider": "openai", "model": "gpt-5"}
        assert client.put("/api/settings/ai/chat-model", json=body).status_code == 403
        assert client.put("/api/settings/ai/chat-model", json={"provider": "openai", "model": "whisper-1"}, headers=DANA).status_code == 400
        res = client.put("/api/settings/ai/chat-model", json=body, headers=DANA).json()
        assert res["chat_provider"] == "openai" and res["chat_model"] == "gpt-5"
        res = client.put("/api/settings/ai/chat-model", json={"provider": "anthropic", "model": "claude-haiku-5-5"}, headers=DANA).json()
        assert res["chat_provider"] == "anthropic" and res["chat_model"] == "claude-haiku-5-5"
        assert "CHAT_MODEL=claude-haiku-5-5" in (tmp_path / ".env").read_text()
    finally:
        get_settings.cache_clear()
        ai_settings._MODEL_CACHE.clear()


def test_composer_model_and_effort_reach_the_provider(monkeypatch):
    from app import ai_settings
    from app.providers import anthropic_provider

    monkeypatch.setattr(ai_settings, "available_models",
                        lambda provider, refresh=False: [{"id": "claude-opus-5-5", "label": "Claude Opus 5.5"}] if provider == "anthropic" else [])
    seen = {}

    def fake_chat(history, text, label, system="", *, model=None, effort=None):
        seen.update(model=model, effort=effort)
        return "ok"

    monkeypatch.setattr(anthropic_provider, "chat", fake_chat)
    sid = _session()
    body = {"session_id": sid, "destination_id": "counsel_workspace", "text": "Draft a short agenda for Thursday.",
            "model": {"provider": "anthropic", "id": "claude-opus-5-5"}, "effort": "high"}
    res = client.post("/api/chat", json=body).json()
    assert res["sent"] and res["reply"] == "ok" and seen == {"model": "claude-opus-5-5", "effort": "high"}
    # A model the key can't use is refused before anything is sent.
    body["model"]["id"] = "claude-imaginary-9"
    assert client.post("/api/chat", json=body).status_code == 400
    body.update(model={"provider": "anthropic", "id": "claude-opus-5-5"}, effort="extreme")
    assert client.post("/api/chat", json=body).status_code == 422


def test_openai_reasoning_effort_only_for_reasoning_models():
    from app.providers.openai_provider import _payload

    assert _payload("gpt-5-mini", [], "high")["reasoning_effort"] == "high"
    assert "reasoning_effort" not in _payload("gpt-4o-mini", [], "high")
