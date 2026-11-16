"""Online, a visitor's own Ollama models (D-054): the browser asks them, the server still decides.

The server never reaches the visitor's computer. For a `local:<model>` destination it runs the
gate as usual, then hands back the prompt for the browser to send; the browser posts the
answer to /reply so the chat and its taint stay complete.
"""

import pytest
from fastapi.testclient import TestClient

from app import access
from app.config import get_settings
from app.main import app

from tests.test_hosted import ADVICE, _invited, hosted  # noqa: F401  (fixture)

LOCAL = "local:llama3.2:latest"


def _chat(c: TestClient, sid: str, text: str, dest: str = LOCAL):
    return c.post("/api/chat", json={"session_id": sid, "destination_id": dest, "text": text})


def test_config_tells_the_page_to_find_models_in_the_browser(hosted):
    assert _invited().get("/api/config").json()["local_models"] == "browser"


def test_a_local_send_is_decided_on_the_server_and_answered_in_the_browser(hosted):
    c = _invited()
    sid = c.post("/api/sessions").json()["id"]
    res = _chat(c, sid, ADVICE).json()
    # Local destinations are protected: privileged content is Green there, not blocked.
    assert res["sent"] is True and res["verdict"]["light"] == "green"
    assert res["verdict"]["destination_tier"] == "protected"
    assert res["reply_mode"] == "browser" and res["reply"] is None
    req = res["local_request"]
    assert req["model"] == "llama3.2:latest"
    assert req["messages"][-1] == {"role": "user", "content": ADVICE}

    # Until the browser reports back, the chat holds only the user's message.
    msgs = c.get(f"/api/sessions/{sid}").json()["messages"]
    assert [m["role"] for m in msgs] == ["user"]

    session = c.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "Hold at 2x fees."}).json()
    assert [m["role"] for m in session["messages"]] == ["user", "assistant"]
    reply = session["messages"][-1]
    assert reply["text"] == "Hold at 2x fees."
    # Derived content inherits the session's taint (TT-01), whatever the browser says.
    assert session["taint"] == "likely" and reply["level"] == "likely"


def test_the_next_prompt_carries_the_earlier_turns(hosted):
    c = _invited()
    sid = c.post("/api/sessions").json()["id"]
    _chat(c, sid, "What is a limitation of liability clause?")
    c.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "It caps damages."})
    roles = [m["role"] for m in _chat(c, sid, "And indemnity?").json()["local_request"]["messages"]]
    assert roles[-3:] == ["user", "assistant", "user"]


def test_a_reply_without_an_allowed_send_is_refused(hosted):
    c = _invited()
    sid = c.post("/api/sessions").json()["id"]
    # Nothing sent yet.
    assert c.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "x"}).status_code == 409
    _chat(c, sid, "hello")
    c.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "hi"})
    # Already answered: a second reply can't be slipped in.
    assert c.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "again"}).status_code == 409
    # Only local destinations are answered in the browser.
    assert c.post(f"/api/sessions/{sid}/reply", json={"destination_id": "consumer_sim", "text": "x"}).status_code == 409


def test_a_blocked_send_leaves_nothing_to_reply_to(hosted):
    c = _invited()
    sid = c.post("/api/sessions").json()["id"]
    assert _chat(c, sid, ADVICE, dest="consumer_sim").json()["sent"] is False
    assert c.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "x"}).status_code == 409


def test_another_person_cannot_reply_into_your_chat(hosted):
    pat, sam = _invited("Pat Lee"), _invited("Sam Ortiz")
    sid = pat.post("/api/sessions").json()["id"]
    _chat(pat, sid, "hello")
    assert sam.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "x"}).status_code == 404


@pytest.mark.parametrize("dest", ["local:", "local:bad name", "local:" + "x" * 101, "local:<script>"])
def test_odd_model_names_are_refused(hosted, dest):
    c = _invited()
    sid = c.post("/api/sessions").json()["id"]
    assert _chat(c, sid, "hello", dest=dest).status_code in (400, 404)


def test_replies_are_capped_in_size(hosted):
    c = _invited()
    sid = c.post("/api/sessions").json()["id"]
    _chat(c, sid, "hello")
    assert c.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "x" * 50_001}).status_code == 422


def test_the_reply_route_does_not_exist_locally():
    assert get_settings().hosted is False
    c = TestClient(app)
    sid = c.post("/api/sessions", headers={"X-User": "Tom Becker"}).json()["id"]
    r = c.post(f"/api/sessions/{sid}/reply", json={"destination_id": LOCAL, "text": "x"}, headers={"X-User": "Tom Becker"})
    assert r.status_code == 404
    assert c.get("/api/config", headers={"X-User": "Tom Becker"}).json()["local_models"] == "server"
    access.reset_throttles()
