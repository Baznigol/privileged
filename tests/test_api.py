"""End-to-end flows through the API in rules-only mode (no network)."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

ADVICE = (
    "From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\n"
    "To: Tom Becker <t.becker@bramblewood.example>\n"
    "Privileged & Confidential\n\n"
    "My advice is no. Uncapped indemnity exposes us to liability. I recommend we hold at 2x fees."
)


def _session() -> str:
    return client.post("/api/sessions").json()["id"]


def _chat(sid, dest, text, **extra):
    return client.post("/api/chat", json={"session_id": sid, "destination_id": dest, "text": text, **extra}).json()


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


def test_attestation_by_unknown_attorney_is_rejected():
    sid = _session()
    res = _chat(sid, "enterprise_no_counsel", ADVICE, attestation={"attorney": "Some Person", "matter_id": "BW-COM-2026-031"})
    assert res["sent"] is False
    assert res["attestation_error"]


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
    released = client.post(f"/api/sessions/{sid}/release", json={"attorney": "Dana Ruiz", "matter_id": "BW-COM-2026-031"}).json()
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
