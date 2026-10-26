"""Adding people, recording departures, and signing in with the demo password (D-037, D-038)."""

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.detector import people
from app.main import app

client = TestClient(app)
DANA = {"X-User": "Dana Ruiz"}


@pytest.fixture(autouse=True)
def fresh_roster(tmp_path, monkeypatch):
    monkeypatch.setattr(people, "LOCAL_ROSTER", tmp_path / "roster_local.yaml")
    people.load_roster.cache_clear()
    yield
    people.load_roster.cache_clear()


def test_only_attorneys_add_people_and_the_new_attorney_counts_as_counsel():
    body = {"name": "Grace Whitfield", "title": "Senior Counsel, Employment", "kind": "attorney",
            "email": "g.whitfield@bramblewood.example"}
    assert client.post("/api/people", json=body).status_code == 403  # default user is an employee
    added = client.post("/api/people", json=body, headers=DANA).json()
    assert added["kind"] == "attorney" and added["current"] and added["added_in_app"]
    # She can now confirm counsel direction, and the detector treats her advice as counsel's.
    assert "Grace Whitfield" in client.get("/api/config").json()["attorneys"]
    sid = client.post("/api/sessions").json()["id"]
    advice = ("From: Grace Whitfield <g.whitfield@bramblewood.example>\nTo: Tom Becker\n\n"
              "My advice is not to terminate him this week; it exposes us to a retaliation claim.")
    verdict = client.post("/api/evaluate", json={"session_id": sid, "destination_id": "consumer_sim", "text": advice, "mode": "send"}).json()
    assert verdict["light"] == "red" and "AC-01" in verdict["rule_ids"]
    # No duplicates, and outside counsel need a firm.
    assert client.post("/api/people", json=body, headers=DANA).status_code == 400
    oc = {"name": "Ines Duarte", "title": "Partner", "kind": "outside_counsel", "email": "ines@duartelaw.example"}
    assert client.post("/api/people", json=oc, headers=DANA).status_code == 400
    oc["firm"] = "Duarte Law"
    assert client.post("/api/people", json=oc, headers=DANA).json()["firm"] == "Duarte Law"
    assert "duartelaw.example" in people.load_roster().counsel_domains


def test_marking_someone_as_left_keeps_their_history():
    client.post("/api/people", json={"name": "Hal Ortiz", "title": "Sales Engineer", "kind": "business", "start": "2024-01-08"}, headers=DANA)
    left = client.post("/api/people/leave", json={"name": "Hal Ortiz", "end": "2026-09-30"}, headers=DANA).json()
    assert left["current"] is False and left["left"] == "2026-09-30"
    hal = next(p for p in people.load_roster().people if p.name == "Hal Ortiz")
    from datetime import date
    assert hal.role_at(date(2025, 6, 1)).role == "business" and hal.role_at(None) is None
    # Not before they started, not twice, and not yourself.
    client.post("/api/people", json={"name": "Ada Brandt", "title": "Analyst", "kind": "business", "start": "2026-10-01"}, headers=DANA)
    assert client.post("/api/people/leave", json={"name": "Ada Brandt", "end": "2026-09-01"}, headers=DANA).status_code == 400
    assert client.post("/api/people/leave", json={"name": "Hal Ortiz"}, headers=DANA).status_code == 400
    assert client.post("/api/people/leave", json={"name": "Dana Ruiz"}, headers=DANA).status_code == 400


def test_sign_in_with_the_shared_demo_password(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "password")
    monkeypatch.setenv("DEMO_PASSWORD", "test-password")
    get_settings.cache_clear()
    try:
        c = TestClient(app)
        # Without signing in you're the default employee account: the app works, attorney actions don't.
        assert c.get("/api/me").json()["name"] == "Tom Becker"
        assert c.post("/api/people", json={"name": "Ann Example", "title": "Counsel", "kind": "attorney"}).status_code == 403
        assert c.post("/api/login", json={"login": "Dana Ruiz", "password": "nope"}).status_code == 401
        assert c.post("/api/login", json={"login": "nobody@x.example", "password": "test-password"}).status_code == 401
        assert c.post("/api/login", json={"login": "Leo Marsh", "password": "test-password"}).status_code == 401  # has left
        me = c.post("/api/login", json={"login": "d.ruiz@bramblewood.example", "password": "test-password"})
        assert me.status_code == 200 and me.json()["role"] == "attorney"
        assert "httponly" in me.headers["set-cookie"].lower()
        assert c.get("/api/me").json()["name"] == "Dana Ruiz"
        # The X-User header no longer decides who you are.
        assert c.get("/api/me", headers={"X-User": "Tom Becker"}).json()["name"] == "Dana Ruiz"
        assert c.get("/api/sessions").status_code == 200
        c.post("/api/logout")
        assert c.get("/api/me").json()["name"] == "Tom Becker"
    finally:
        get_settings.cache_clear()
