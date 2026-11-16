"""The online version (D-052, D-056): startup refusals, accounts, private workspaces, hardening.

Sign-up, sign-in and the account log have their own tests in tests/test_accounts.py."""

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import access, accounts, ai_settings
from app.config import get_settings, hosted_problems
from app.detector import people
from app.main import app

FAKE_KEY = "sk-ant-api03-TESTONLY-Zq8vR2mXk4LpW7nB9cYdF3hJ6tGs"
STRONG = "a-long-random-demo-password-for-tests"
PASSWORD = "correct horse battery staple"
ADVICE = (
    "From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\n"
    "To: Tom Becker <t.becker@bramblewood.example>\n"
    "Privileged & Confidential\n\n"
    "My advice is no. Uncapped indemnity exposes us to liability. I recommend we hold at 2x fees."
)


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    """The app as it runs online, on its own database, with a (fake) key set."""
    monkeypatch.setenv("HOSTED", "true")
    monkeypatch.setenv("AUTH_MODE", "password")
    monkeypatch.setenv("DEMO_PASSWORD", STRONG)
    monkeypatch.setenv("PP_DB_PATH", str(tmp_path / "hosted.db"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    monkeypatch.setenv("CHAT_PROVIDER", "none")  # replies stay simulated: no network in tests
    monkeypatch.setenv("GATE_MODE", "rules_only")
    monkeypatch.setattr(people, "LOCAL_ROSTER", tmp_path / "roster_local.yaml")
    monkeypatch.setattr(ai_settings, "_anthropic_models", lambda key: [{"id": "m", "label": "M"}])
    get_settings.cache_clear()
    access.reset_throttles()
    try:
        yield
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        access.reset_throttles()


def _client() -> TestClient:
    # https, so the Secure cookies are sent back.
    return TestClient(app, base_url="https://testserver")


def _email(name: str) -> str:
    return name.lower().replace(" ", ".") + "@example.com"


def _invited(name: str = "Pat Lee", role: str = "employee") -> TestClient:
    """A person Richard has added, who has used their sign-up link: signed in, in their own browser."""
    _, token = accounts.add(_email(name), name, role)
    c = _client()
    assert c.post("/api/account/signup", json={"token": token, "password": PASSWORD}).status_code == 200
    return c


# ---- startup ----

def _settings(**env):
    import os
    old = dict(os.environ)
    os.environ.update({"HOSTED": "true", "AUTH_MODE": "password", "DEMO_PASSWORD": STRONG, **env})
    get_settings.cache_clear()
    try:
        return get_settings()
    finally:
        os.environ.clear()
        os.environ.update(old)
        get_settings.cache_clear()


def test_a_safe_hosted_configuration_has_no_problems():
    assert hosted_problems(_settings()) == []


@pytest.mark.parametrize("env, phrase", [
    ({"AUTH_MODE": "header"}, "AUTH_MODE"),
    ({"DEMO_MODE": "true"}, "DEMO_MODE"),
    ({"AUDIT_RAW_TEXT_DEBUG": "true"}, "AUDIT_RAW_TEXT_DEBUG"),
    ({"CLASSIFIER_PROVIDER": "ollama"}, "CLASSIFIER_PROVIDER"),
])
def test_unsafe_hosted_settings_are_refused(env, phrase):
    problems = hosted_problems(_settings(**env))
    assert any(phrase in p for p in problems)


def test_nothing_is_refused_locally():
    s = _settings(HOSTED="false", DEMO_PASSWORD="page", AUTH_MODE="header")
    assert hosted_problems(s) == []


# ---- the gate ----

def test_without_signing_in_nothing_is_reachable(hosted):
    c = _client()
    assert c.get("/api/sessions").status_code == 401
    assert c.get("/api/config").status_code == 401
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/signin"
    assert c.get("/signin").status_code == 200
    assert c.get("/signup").status_code == 200
    assert c.get("/static/styles.css").status_code == 200
    assert c.get("/static/app.js", follow_redirects=False).status_code == 303


def test_signing_in_opens_the_app_with_a_safe_cookie(hosted):
    _invited()
    c = _client()
    r = c.post("/api/account/signin", json={"email": "PAT.LEE@example.com ", "password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert c.get("/api/sessions").status_code == 200
    assert c.get("/").status_code == 200


def test_disabling_an_account_locks_the_person_out(hosted):
    c = _invited()
    assert c.get("/api/sessions").status_code == 200
    accounts.disable(_email("Pat Lee"))
    assert c.get("/api/sessions").status_code == 401
    assert _client().post("/api/account/signin", json={"email": _email("Pat Lee"), "password": PASSWORD}).status_code == 401


def test_each_person_is_only_themselves(hosted):
    c = _invited("Pat Lee")
    me = c.get("/api/me").json()
    assert me["name"] == "Pat Lee" and me["role"] == "employee"
    # No switching into the demo roster, with or without the old shared password.
    assert c.post("/api/login", json={"login": "Dana Ruiz", "password": STRONG}).status_code == 404
    assert c.post("/api/logout").status_code == 404
    assert c.get("/api/me", headers={"X-User": "Dana Ruiz"}).json()["name"] == "Pat Lee"
    users = c.get("/api/config").json()["users"]
    assert [u["name"] for u in users] == ["Pat Lee"]  # no one else's account, and no emails
    assert all("email" not in u for u in users)


def test_only_attorney_accounts_can_attest_online(hosted):
    pat, sam = _invited("Pat Lee"), _invited("Sam Ortiz", role="attorney")
    sid = pat.post("/api/sessions").json()["id"]
    attest = {"attorney": "Dana Ruiz", "matter_id": "BW-LIT-2026-014"}  # a fictional roster attorney
    body = {"session_id": sid, "destination_id": "enterprise_no_counsel", "text": ADVICE, "attestation": attest}
    assert pat.post("/api/chat", json=body).status_code == 403
    assert pat.get("/api/config").json()["attorneys"] == ["Sam Ortiz"]
    sid2 = sam.post("/api/sessions").json()["id"]
    body = {**body, "session_id": sid2, "attestation": {"attorney": "Sam Ortiz", "matter_id": "BW-LIT-2026-014"}}
    assert sam.post("/api/chat", json=body).json()["sent"] is True


def test_an_attorney_account_decides_another_persons_review(hosted):
    pat, sam = _invited("Pat Lee"), _invited("Sam Ortiz", role="attorney")
    sid = pat.post("/api/sessions").json()["id"]
    item = pat.post("/api/reviews", json={"kind": "message", "session_id": sid, "destination_id": "enterprise_no_counsel",
                                          "text": ADVICE, "assigned_to": "Sam Ortiz"}).json()
    assert [r["id"] for r in sam.get("/api/reviews").json()] == [item["id"]]
    r = sam.post(f"/api/reviews/{item['id']}/decide", json={"decision": "approve", "matter_id": "BW-LIT-2026-014"})
    assert r.status_code == 200 and r.json()["sent"] is True
    # The message landed in Pat's chat and Pat's log, not Sam's.
    assert len(pat.get(f"/api/sessions/{sid}").json()["messages"]) == 2
    assert any(row["attesting_attorney"] == "Sam Ortiz" for row in pat.get("/api/audit").json())
    assert sam.get(f"/api/sessions/{sid}").status_code == 404
    assert sam.get("/api/sessions").json() == []


def test_an_employee_cannot_decide_or_see_others_reviews(hosted):
    pat, kim = _invited("Pat Lee"), _invited("Kim Wu")
    sid = pat.post("/api/sessions").json()["id"]
    item = pat.post("/api/reviews", json={"kind": "release", "session_id": sid}).json()
    assert kim.get("/api/reviews").json() == []
    assert kim.post(f"/api/reviews/{item['id']}/decide", json={"decision": "decline"}).status_code == 403


def test_each_person_gets_a_rate_limit(hosted, monkeypatch):
    monkeypatch.setitem(access.LIMITS, "/api/evaluate", 3)
    c = _invited()
    sid = c.post("/api/sessions").json()["id"]
    body = {"session_id": sid, "destination_id": "consumer_sim", "text": "Lunch?", "mode": "live"}
    statuses = [c.post("/api/evaluate", json=body).status_code for _ in range(4)]
    assert statuses == [200, 200, 200, 429]
    assert _invited("Sam Ortiz").post("/api/evaluate", json=body).status_code == 404  # not Sam's chat, not throttled


# ---- private workspaces ----

def test_people_cannot_see_each_others_chats_reviews_or_log(hosted):
    pat, sam = _invited("Pat Lee"), _invited("Sam Ortiz")
    sid = pat.post("/api/sessions").json()["id"]
    pat.post("/api/chat", json={"session_id": sid, "destination_id": "consumer_sim", "text": ADVICE})
    pat.post("/api/reviews", json={"kind": "message", "session_id": sid, "destination_id": "consumer_sim", "text": ADVICE})

    assert [s["id"] for s in pat.get("/api/sessions").json()] == [sid]
    assert pat.get("/api/audit").json() and pat.get("/api/reviews").json()

    assert sam.get("/api/sessions").json() == []
    assert sam.get(f"/api/sessions/{sid}").status_code == 404
    assert sam.post("/api/chat", json={"session_id": sid, "destination_id": "consumer_sim", "text": "hi"}).status_code == 404
    assert sam.get("/api/audit").json() == []
    assert sam.get("/api/audit.csv").text.count("\n") == 1  # header only
    assert sam.get("/api/reviews").json() == []


# ---- hardening ----

@pytest.mark.parametrize("method, path, body", [
    ("put", "/api/settings/ai/key", {"provider": "anthropic", "key": "sk-ant-other"}),
    ("delete", "/api/settings/ai/key/anthropic", None),
    ("put", "/api/settings/ai/chat-provider", {"provider": "openai"}),
    ("put", "/api/settings/ai/chat-model", {"provider": "anthropic", "model": "m"}),
    ("put", "/api/settings/ai/ollama", {"url": "http://localhost:11434"}),
    ("post", "/api/people", {"name": "New Person", "kind": "attorney", "title": "Counsel"}),
    ("post", "/api/people/leave", {"name": "Dana Ruiz"}),
])
def test_keys_models_and_roster_cannot_be_changed_online(hosted, method, path, body):
    c = _invited()
    r = getattr(c, method)(path, **({"json": body} if body else {}))
    assert r.status_code == 403 and "managed on the server" in r.json()["detail"]


def test_no_response_contains_the_key_or_any_part_of_it(hosted):
    c = _invited()
    sid = c.post("/api/sessions").json()["id"]
    c.post("/api/chat", json={"session_id": sid, "destination_id": "consumer_sim", "text": ADVICE})
    paths = [r.path for r in app.routes if isinstance(r, APIRoute) and "GET" in r.methods and "{" not in r.path]
    paths += [f"/api/sessions/{sid}", "/api/settings/ai/models?refresh=true"]
    pieces = {FAKE_KEY[i:i + 8] for i in range(len(FAKE_KEY) - 7)}
    for path in paths:
        text = c.get(path).text
        leaked = [p for p in pieces if p in text]
        assert not leaked, f"{path} leaks part of the key: {leaked[:2]}"
    assert c.get("/api/config").json()["ai"]["anthropic"]["hint"] is None


def test_docs_reset_and_server_side_local_models_are_off(hosted):
    c = _invited()
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert c.get(path).status_code == 404
    assert c.post("/api/demo/reset").status_code == 404
    # The server never looks for models on its own machine online; a visitor's own models
    # are found by their browser (D-054, tests/test_hosted_local.py).
    assert not any(d["id"].startswith("local:") for d in c.get("/api/destinations").json())


def test_security_headers_are_set(hosted):
    for r in (_client().get("/signin"), _invited().get("/")):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert "max-age" in r.headers["strict-transport-security"]


def test_the_local_app_is_unchanged():
    c = TestClient(app)
    assert get_settings().hosted is False
    assert c.get("/api/sessions").status_code == 200
    assert c.post("/api/account/signin", json={"email": "a@b.co", "password": "x"}).status_code == 404
    assert c.get("/signin").status_code == 404
    assert "x-frame-options" not in c.get("/").headers
