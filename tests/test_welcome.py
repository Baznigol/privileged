"""The welcome screen (D-061): new accounts say who they are before anything else, once."""

import pytest

from app import accounts

from tests.test_hosted import PASSWORD, _client, hosted  # noqa: F401  (fixture)


def _signed_up(role: str = "employee"):
    """Signed up, but hasn't answered the welcome screen yet."""
    _, token = accounts.add("pat@example.com", "Pat Lee", role)
    c = _client()
    assert c.post("/api/account/signup", json={"token": token, "password": PASSWORD}).status_code == 200
    return c


def test_a_new_account_sees_the_welcome_screen_before_anything_else(hosted):
    c = _signed_up()
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/welcome"
    assert c.get("/welcome").status_code == 200
    assert c.get("/api/sessions").status_code == 403
    assert c.get("/api/me").json()["onboarded"] is False
    assert c.get("/static/styles.css").status_code == 200


@pytest.mark.parametrize("kind, role, title", [
    ("in_house_attorney", "attorney", "In-house attorney"),
    ("outside_counsel", "attorney", "Outside counsel"),
    ("legal_staff", "employee", "Legal staff"),
    ("business_employee", "employee", "Employee"),
    ("independent", "employee", "Individual"),
])
def test_the_answer_sets_the_role(hosted, kind, role, title):
    c = _signed_up()
    r = c.post("/api/account/profile", json={"kind": kind, "organization": "Bramblewood Networks"})
    assert r.status_code == 200 and r.json()["role"] == role and r.json()["title"] == title
    me = c.get("/api/me").json()
    assert me["role"] == role and me["onboarded"] is True
    assert c.get("/api/sessions").status_code == 200
    assert c.get("/welcome", follow_redirects=False).headers["location"] == "/"


def test_the_invite_role_is_not_the_answer(hosted):
    c = _signed_up(role="attorney")  # whatever the invite said
    c.post("/api/account/profile", json={"kind": "business_employee"})
    assert c.get("/api/me").json()["role"] == "employee"


def test_it_can_be_answered_only_once(hosted):
    c = _signed_up()
    c.post("/api/account/profile", json={"kind": "business_employee"})
    r = c.post("/api/account/profile", json={"kind": "in_house_attorney"})
    assert r.status_code == 400 and "already set" in r.json()["detail"]
    assert c.get("/api/me").json()["role"] == "employee"


def test_richard_can_let_someone_answer_again(hosted):
    c = _signed_up()
    c.post("/api/account/profile", json={"kind": "business_employee"})
    assert accounts._main(["profile-reset", "pat@example.com"]) == 0
    assert c.get("/", follow_redirects=False).headers["location"] == "/welcome"
    assert c.post("/api/account/profile", json={"kind": "outside_counsel"}).json()["role"] == "attorney"


def test_bad_answers_are_refused_and_the_name_can_be_corrected(hosted):
    c = _signed_up()
    assert c.post("/api/account/profile", json={"kind": "admin"}).status_code == 400
    r = c.post("/api/account/profile", json={"kind": "independent", "organization": "Ignored Inc", "name": "  Pat  Q. Lee "})
    assert r.json()["name"] == "Pat Q. Lee"
    assert accounts.get_by_email("pat@example.com")["organization"] is None
    assert "profile_set_independent" in [e["event"] for e in accounts.events("pat@example.com")]
