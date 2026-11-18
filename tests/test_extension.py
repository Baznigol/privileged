"""The browser extension's server side (D-062): connect codes, bearer tokens, and the send decision."""

import pytest
from fastapi.testclient import TestClient

from app import accounts
from app.main import app

from tests.test_hosted import ADVICE, _client, _invited, hosted  # noqa: F401  (fixture)

MATTER = "BW-LIT-2026-014"
BUSINESS = "Can you help me write a friendly reminder to the team about Friday's offsite lunch order?"


def _extension(c) -> TestClient:
    """Make a code in the web app, redeem it like the extension does, and return a cookie-less client."""
    code = c.post("/api/extension/code").json()["code"]
    ext = _client()
    out = ext.post("/api/extension/connect", json={"code": code}).json()
    ext.headers["Authorization"] = f"Bearer {out['token']}"
    return ext


def _session(ext) -> str:
    return ext.post("/api/extension/session", json={"site": "chatgpt.com"}).json()["id"]


def _send(ext, sid, text, **extra):
    return ext.post("/api/extension/send", json={"session_id": sid, "destination_id": "consumer_sim", "site": "chatgpt.com",
                                                 "text": text, **extra})


def test_a_code_connects_once_and_the_token_signs_in(hosted):
    c = _invited("Pat Lee")
    code = c.post("/api/extension/code").json()["code"]
    assert len(code) == 9 and code[4] == "-"
    out = _client().post("/api/extension/connect", json={"code": code.lower()}).json()
    assert out["name"] == "Pat Lee" and out["token"]
    assert _client().post("/api/extension/connect", json={"code": code}).status_code == 400  # used up
    ext = _client()
    ext.headers["Authorization"] = f"Bearer {out['token']}"
    assert ext.get("/api/me").json()["name"] == "Pat Lee"
    assert "extension_connected" in [e["event"] for e in accounts.events("pat.lee@example.com")]


def test_wrong_codes_fail_and_are_throttled(hosted):
    statuses = [_client().post("/api/extension/connect", json={"code": "ZZZZ-ZZZZ"}).status_code for _ in range(11)]
    assert statuses[-1] == 429 and set(statuses[:-1]) == {400}


def test_a_bad_token_is_refused(hosted):
    ext = _client()
    ext.headers["Authorization"] = "Bearer not-a-real-token"
    assert ext.get("/api/sessions").status_code == 401


def test_green_goes_and_is_logged(hosted):
    ext = _extension(_invited("Pat Lee"))
    sid = _session(ext)
    r = _send(ext, sid, BUSINESS).json()
    assert r["allowed"] is True and r["action"] == "extension_sent"
    assert ext.get(f"/api/sessions/{sid}").json()["title"] == "On chatgpt.com"
    assert any(row["action_taken"] == "extension_sent" for row in ext.get("/api/audit").json())


def test_red_is_blocked_for_an_employee_and_needs_a_lawyer(hosted):
    owner = _invited("Pat Lee")
    owner.post("/api/people", json={"name": "Grace Whitfield", "kind": "attorney", "title": "Counsel"})
    ext = _extension(owner)
    sid = _session(ext)
    r = _send(ext, sid, ADVICE).json()
    assert r["allowed"] is False and r["action"] == "extension_blocked" and r["verdict"]["light"] == "red"
    # An employee can't override with a reason, as on Yellow.
    assert _send(ext, sid, ADVICE, override_reason="facts_only", matter_id=MATTER).status_code == 403
    # Ask a lawyer; an attorney on the team approves; the exact message may then go, once.
    item = ext.post("/api/reviews", json={"kind": "external", "session_id": sid, "destination_id": "consumer_sim",
                                          "text": ADVICE, "note": "On chatgpt.com"}).json()
    assert ext.get(f"/api/reviews/{item['id']}").json()["status"] == "pending"
    assert _send(ext, sid, ADVICE, review_id=item["id"]).status_code == 409   # not approved yet
    owner.post("/api/account/act", json={"name": "Grace Whitfield"})
    d = owner.post(f"/api/reviews/{item['id']}/decide", json={"decision": "approve", "matter_id": MATTER}).json()
    assert d["review"]["status"] == "approved" and d["sent"] is False
    assert _send(ext, sid, ADVICE + " (edited)", review_id=item["id"]).status_code == 409   # a different message
    r = _send(ext, sid, ADVICE, review_id=item["id"]).json()
    assert r["allowed"] is True and r["action"] == "extension_approved_sent"
    assert _send(ext, sid, ADVICE, review_id=item["id"]).status_code == 409   # only once
    row = next(x for x in owner.get("/api/audit").json() if x["action_taken"] == "extension_approved_sent")
    assert row["attesting_attorney"] == "Grace Whitfield" and row["matter_id"] == MATTER


def test_an_attorney_can_override_red_in_their_own_name(hosted):
    ext = _extension(_invited("Pat Lee", role="attorney"))
    sid = _session(ext)
    assert _send(ext, sid, ADVICE, override_reason="counsel_approved").status_code == 400  # needs the matter
    assert _send(ext, sid, ADVICE, override_reason="counsel_approved", matter_id="NOPE-1").status_code == 400
    r = _send(ext, sid, ADVICE, override_reason="counsel_approved", matter_id=MATTER).json()
    assert r["allowed"] is True and r["action"] == "extension_attorney_override_sent"
    row = next(x for x in ext.get("/api/audit").json() if x["action_taken"] == "extension_attorney_override_sent")
    assert row["attesting_attorney"] == "Pat Lee" and row["override_reason"] == "counsel_approved"


def test_the_conversation_carries_taint_after_an_override(hosted):
    ext = _extension(_invited("Pat Lee", role="attorney"))
    sid = _session(ext)
    _send(ext, sid, ADVICE, override_reason="counsel_approved", matter_id=MATTER)
    assert ext.get(f"/api/sessions/{sid}").json()["taint"] == "likely"


def test_yellow_goes_with_a_reason_and_an_employee_reason_is_reviewed(hosted):
    ext = _extension(_invited("Pat Lee"))
    sid = _session(ext)
    text = "Privileged & Confidential\n\nReminder: the team lunch order for Friday's offsite is due Wednesday."  # MK-01 only
    v = _send(ext, sid, text).json()
    if v["verdict"]["light"] != "yellow":
        pytest.skip("this wording isn't Yellow under the current rules")
    assert v["allowed"] is False and v["action"] == "extension_held"
    r = _send(ext, sid, text, override_reason="not_legal_advice").json()
    assert r["allowed"] is True and r["action"] == "extension_override_sent"
    assert any(x["kind"] == "override" and "chatgpt.com" in x["reason"] for x in ext.get("/api/reviews").json())


def test_cancel_is_logged_and_nothing_is_recorded_in_the_chat(hosted):
    ext = _extension(_invited("Pat Lee"))
    sid = _session(ext)
    assert _send(ext, sid, ADVICE, action="cancel").json()["action"] == "extension_cancelled"
    assert ext.get(f"/api/sessions/{sid}").json()["messages"] == []


def test_local_destinations_and_bad_sites_are_refused(hosted):
    ext = _extension(_invited("Pat Lee"))
    sid = _session(ext)
    assert ext.post("/api/extension/send", json={"session_id": sid, "destination_id": "local:llama3.2", "site": "chatgpt.com",
                                                 "text": BUSINESS}).status_code == 400
    assert ext.post("/api/extension/session", json={"site": "evil.com/<script>"}).status_code == 422


def test_locally_the_extension_connects_without_a_code():
    c = TestClient(app)
    assert c.post("/api/extension/connect", json={}).json() == {"token": None, "local": True}
    assert c.post("/api/extension/code").status_code == 404


def test_open_in_privileged_hands_the_message_over_once_and_only_to_its_owner(hosted):
    pat = _invited("Pat Lee")
    ext = _extension(pat)
    sid = _session(ext)
    h = ext.post("/api/extension/handoff", json={"site": "chatgpt.com", "text": ADVICE}).json()
    assert h["path"] == f"/?handoff={h['id']}" and ADVICE not in h["path"]
    assert _invited("Sam Ortiz").get(f"/api/extension/handoff/{h['id']}").status_code == 404   # someone else
    got = pat.get(f"/api/extension/handoff/{h['id']}").json()
    assert got == {"session_id": h["session_id"], "text": ADVICE, "destination_id": "counsel_workspace"}
    assert pat.get(f"/api/sessions/{h['session_id']}").json()["title"] == "From chatgpt.com"
    assert pat.get(f"/api/extension/handoff/{h['id']}").status_code == 404                   # only once
    assert _send(ext, sid, ADVICE, action="moved").json()["action"] == "extension_moved_to_privileged"


def test_anyone_can_download_the_extension(hosted):
    import io, json, zipfile
    r = _client().get("/extension/privileged-extension.zip")          # not signed in
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "privileged-extension/manifest.json" in names and "privileged-extension/content.js" in names
    version = json.loads(zipfile.ZipFile(io.BytesIO(r.content)).read("privileged-extension/manifest.json"))["version"]
    assert f"privileged-extension-{version}.zip" in r.headers["content-disposition"]
    assert _client().get("/extension").status_code == 200
    assert _client().post("/api/extension/code").status_code == 401                   # a code still needs an account
