"""Each online account's own team (D-057): add attorneys and employees, switch between them."""

import pytest

from tests.test_hosted import ADVICE, _invited, hosted  # noqa: F401  (fixture)

MATTER = "BW-LIT-2026-014"


def _add(c, name, kind="attorney", title="Counsel"):
    return c.post("/api/people", json={"name": name, "kind": kind, "title": title})


def test_the_owner_adds_attorneys_and_employees(hosted):
    c = _invited("Pat Lee")
    assert _add(c, "Grace Whitfield").status_code == 200
    assert _add(c, "Omar Haddad", kind="business", title="Sales Director").json()["role"] == "employee"
    assert _add(c, "Ines Moreau", kind="outside_counsel").json()["role"] == "attorney"
    users = c.get("/api/config").json()["users"]
    assert [(u["name"], u["role"]) for u in users] == [
        ("Pat Lee", "employee"), ("Grace Whitfield", "attorney"), ("Omar Haddad", "employee"), ("Ines Moreau", "attorney")]
    assert c.get("/api/config").json()["attorneys"] == ["Grace Whitfield", "Ines Moreau"]


@pytest.mark.parametrize("name", ["Pat Lee", "grace whitfield", "Madonna"])
def test_duplicates_and_single_names_are_refused(hosted, name):
    c = _invited("Pat Lee")
    _add(c, "Grace Whitfield")
    assert _add(c, name).status_code == 400


def test_switching_needs_no_password_and_changes_who_you_are(hosted):
    c = _invited("Pat Lee")
    _add(c, "Grace Whitfield")
    me = c.post("/api/account/act", json={"name": "Grace Whitfield"}).json()
    assert me["name"] == "Grace Whitfield" and me["role"] == "attorney" and me["owner"] is False
    assert c.get("/api/me").json()["name"] == "Grace Whitfield"
    assert c.post("/api/account/act", json={"name": "Pat Lee"}).json()["owner"] is True


def test_the_whole_review_flow_inside_one_account(hosted):
    c = _invited("Pat Lee")  # an employee
    _add(c, "Grace Whitfield")
    sid = c.post("/api/sessions").json()["id"]
    item = c.post("/api/reviews", json={"kind": "message", "session_id": sid, "destination_id": "enterprise_no_counsel",
                                        "text": ADVICE, "assigned_to": "Grace Whitfield"}).json()
    assert c.post(f"/api/reviews/{item['id']}/decide", json={"decision": "approve", "matter_id": MATTER}).status_code == 403
    c.post("/api/account/act", json={"name": "Grace Whitfield"})
    r = c.post(f"/api/reviews/{item['id']}/decide", json={"decision": "approve", "matter_id": MATTER})
    assert r.status_code == 200 and r.json()["sent"] is True
    assert any(row["attesting_attorney"] == "Grace Whitfield" for row in c.get("/api/audit").json())


def test_only_your_teams_attorneys_can_attest(hosted):
    c = _invited("Pat Lee", role="attorney")
    sid = c.post("/api/sessions").json()["id"]
    body = {"session_id": sid, "destination_id": "enterprise_no_counsel", "text": ADVICE}
    # A fictional roster attorney isn't on your team.
    assert c.post("/api/chat", json={**body, "attestation": {"attorney": "Dana Ruiz", "matter_id": MATTER}}).status_code == 403
    r = c.post("/api/chat", json={**body, "attestation": {"attorney": "Pat Lee", "matter_id": MATTER}})
    assert r.json()["sent"] is True


def test_teams_are_private_to_each_account(hosted):
    pat, sam = _invited("Pat Lee"), _invited("Sam Ortiz")
    _add(pat, "Grace Whitfield")
    assert [u["name"] for u in sam.get("/api/config").json()["users"]] == ["Sam Ortiz"]
    assert sam.post("/api/account/act", json={"name": "Grace Whitfield"}).status_code == 400
    assert not any(p.get("team") and p["name"] == "Grace Whitfield" for p in sam.get("/api/people").json())


def test_removing_someone_you_are_acting_as_returns_you_to_yourself(hosted):
    c = _invited("Pat Lee")
    _add(c, "Grace Whitfield")
    c.post("/api/account/act", json={"name": "Grace Whitfield"})
    assert c.post("/api/people/leave", json={"name": "Grace Whitfield"}).status_code == 200
    assert c.get("/api/me").json()["name"] == "Pat Lee"
    assert c.post("/api/people/leave", json={"name": "Pat Lee"}).status_code == 400  # not yourself


def test_the_people_page_shows_your_team_then_the_labeled_demo_roster(hosted):
    c = _invited("Pat Lee")
    _add(c, "Grace Whitfield")
    rows = c.get("/api/people").json()
    assert [r["name"] for r in rows if r.get("team")] == ["Pat Lee", "Grace Whitfield"]
    demo = [r for r in rows if r.get("demo")]
    assert demo and "Dana Ruiz" in {r["name"] for r in demo}
    assert not any(r.get("team") and r.get("demo") for r in rows)


def test_a_new_sign_in_starts_as_yourself(hosted):
    from tests.test_hosted import PASSWORD, _client, _email
    c = _invited("Pat Lee")
    _add(c, "Grace Whitfield")
    c.post("/api/account/act", json={"name": "Grace Whitfield"})
    other = _client()
    other.post("/api/account/signin", json={"email": _email("Pat Lee"), "password": PASSWORD})
    assert other.get("/api/me").json()["name"] == "Pat Lee"
    assert c.get("/api/me").json()["name"] == "Grace Whitfield"
