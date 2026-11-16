"""Accounts for the online version (D-056): allowlist, sign-up links, passwords, the account log."""

from datetime import datetime, timedelta, timezone

import pytest

from app import access, accounts
from app.config import get_settings
from app.db import connect

from tests.test_hosted import PASSWORD, _client, _email, _invited, hosted  # noqa: F401  (fixture)


def _db():
    return connect(get_settings().db_path)


def _events(email: str) -> list[str]:
    return [e["event"] for e in reversed(accounts.events(email))]


# ---- the allowlist ----

def test_only_added_emails_can_sign_up(hosted):
    c = _client()
    assert c.post("/api/account/link", json={"token": "x" * 40}).status_code == 404
    assert c.post("/api/account/signup", json={"token": "x" * 40, "password": PASSWORD}).status_code == 400
    assert c.post("/api/account/signin", json={"email": "stranger@example.com", "password": PASSWORD}).status_code == 401


@pytest.mark.parametrize("email, name, role", [
    ("not-an-email", "Pat Lee", "employee"),
    ("pat@example.com", "Pat Lee", "admin"),
    ("pat@example.com", "  ", "employee"),
])
def test_bad_additions_are_refused(hosted, email, name, role):
    with pytest.raises(accounts.AccountError):
        accounts.add(email, name, role)


def test_an_email_can_be_added_only_once(hosted):
    accounts.add("Pat@Example.com", "Pat Lee", "employee")
    with pytest.raises(accounts.AccountError):
        accounts.add("pat@example.com ", "Pat Lee", "employee")


# ---- sign-up links ----

def test_the_signup_link_shows_the_email_and_works_once(hosted):
    _, token = accounts.add("pat@example.com", "Pat Lee", "employee")
    c = _client()
    info = c.post("/api/account/link", json={"token": token}).json()
    assert info == {"email": "pat@example.com", "name": "Pat Lee", "reset": False}
    r = c.post("/api/account/signup", json={"token": token, "password": PASSWORD})
    assert r.status_code == 200 and r.json()["email"] == "pat@example.com"
    assert c.get("/api/me").json()["name"] == "Pat Lee"  # signed in straight away
    assert _client().post("/api/account/signup", json={"token": token, "password": PASSWORD}).status_code == 400


@pytest.mark.parametrize("password", ["short", "pat@example.com  ", "x" * 201])
def test_weak_passwords_are_refused(hosted, password):
    _, token = accounts.add("pat@example.com", "Pat Lee", "employee")
    r = _client().post("/api/account/signup", json={"token": token, "password": password})
    assert r.status_code in (400, 422)
    assert accounts.link_info(token) is not None  # the link still works for a second try


def test_links_expire(hosted):
    _, token = accounts.add("pat@example.com", "Pat Lee", "employee")
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds")
    _db().execute("UPDATE accounts SET setup_expires = ?", (past,))
    assert _client().post("/api/account/link", json={"token": token}).status_code == 404


def test_a_new_link_replaces_the_old_one(hosted):
    _, old = accounts.add("pat@example.com", "Pat Lee", "employee")
    new = accounts.new_link("pat@example.com")
    assert accounts.link_info(old) is None and accounts.link_info(new) is not None


def test_a_reset_link_sets_a_new_password_and_signs_out_everywhere(hosted):
    c = _invited("Pat Lee")
    token = accounts.new_link(_email("Pat Lee"))
    other = _client()
    assert other.post("/api/account/link", json={"token": token}).json()["reset"] is True
    assert other.post("/api/account/signup", json={"token": token, "password": "a brand new passphrase"}).status_code == 200
    assert c.get("/api/sessions").status_code == 401  # the old browser is signed out
    assert _client().post("/api/account/signin", json={"email": _email("Pat Lee"), "password": PASSWORD}).status_code == 401
    assert _client().post("/api/account/signin", json={"email": _email("Pat Lee"), "password": "a brand new passphrase"}).status_code == 200


def test_a_disabled_account_cannot_use_its_link(hosted):
    _, token = accounts.add("pat@example.com", "Pat Lee", "employee")
    accounts.disable("pat@example.com")
    assert accounts.link_info(token) is None


# ---- sign-in and sign-out ----

def test_wrong_email_and_wrong_password_get_the_same_answer(hosted):
    _invited("Pat Lee")
    c = _client()
    a = c.post("/api/account/signin", json={"email": "nobody@example.com", "password": PASSWORD})
    b = c.post("/api/account/signin", json={"email": _email("Pat Lee"), "password": "wrong password here"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_someone_who_never_set_a_password_cannot_sign_in(hosted):
    accounts.add("pat@example.com", "Pat Lee", "employee")
    assert _client().post("/api/account/signin", json={"email": "pat@example.com", "password": ""}).status_code == 422
    assert _client().post("/api/account/signin", json={"email": "pat@example.com", "password": PASSWORD}).status_code == 401


def test_repeated_failures_are_throttled_by_address_and_by_email(hosted):
    _invited("Pat Lee")
    c = _client()
    body = {"email": _email("Pat Lee"), "password": "wrong password here"}
    statuses = [c.post("/api/account/signin", json=body).status_code for _ in range(access.FAILED_SIGNINS_PER_MINUTE + 1)]
    assert statuses[-1] == 429 and set(statuses[:-1]) == {401}
    # Even the right password waits out the minute: guessing can't be sped up.
    assert c.post("/api/account/signin", json={**body, "password": PASSWORD}).status_code == 429


def test_signing_out_ends_the_session(hosted):
    c = _invited()
    assert c.post("/api/account/signout").status_code == 200
    assert c.get("/api/sessions").status_code == 401


def test_sessions_expire(hosted):
    c = _invited()
    old = (datetime.now(timezone.utc) - timedelta(days=accounts.SESSION_DAYS)).isoformat(timespec="seconds")
    _db().execute("UPDATE account_sessions SET created_at = ?", (old,))
    assert c.get("/api/sessions").status_code == 401


def test_a_role_change_applies_at_once(hosted):
    c = _invited("Pat Lee")
    assert c.get("/api/me").json()["role"] == "employee"
    accounts.set_role(_email("Pat Lee"), "attorney")
    assert c.get("/api/me").json()["role"] == "attorney"


# ---- what is stored, and what is logged ----

def test_passwords_links_and_cookies_are_stored_only_as_hashes(hosted):
    _, token = accounts.add("pat@example.com", "Pat Lee", "employee")
    c = _client()
    c.post("/api/account/signup", json={"token": token, "password": PASSWORD})
    cookie = c.cookies.get(access.ACCOUNT_COOKIE)
    dump = "\n".join(str(tuple(r)) for t in ("accounts", "account_sessions", "account_events")
                     for r in _db().execute(f"SELECT * FROM {t}"))
    assert PASSWORD not in dump and token not in dump and cookie not in dump
    stored = _db().execute("SELECT password_hash FROM accounts").fetchone()[0]
    assert stored.startswith("scrypt$") and accounts.check_password(PASSWORD, stored)
    assert not accounts.check_password("wrong", stored)


def test_the_account_log_records_each_step_without_secrets(hosted):
    c = _invited("Pat Lee")
    c.post("/api/account/signout")
    _client().post("/api/account/signin", json={"email": _email("Pat Lee"), "password": "wrong password here"})
    _client().post("/api/account/signin", json={"email": _email("Pat Lee"), "password": PASSWORD})
    accounts.set_role(_email("Pat Lee"), "attorney")
    accounts.disable(_email("Pat Lee"))
    assert _events(_email("Pat Lee")) == ["account_added", "link_created", "signed_up", "profile_set_business_employee", "signed_out", "sign_in_failed",
                                           "signed_in", "role_set_attorney", "disabled"]
    rows = accounts.events(_email("Pat Lee"))
    assert all(r["ip"] for r in rows if r["event"] in ("signed_up", "signed_in", "sign_in_failed"))
    assert "wrong password here" not in str(rows)


def test_the_command_line_adds_lists_and_disables(hosted, capsys):
    assert accounts._main(["add", "pat@example.com", "Pat Lee"]) == 0
    out = capsys.readouterr().out
    assert "/signup#" in out and "Pat Lee" in out
    assert accounts._main(["list"]) == 0
    assert "pat@example.com" in capsys.readouterr().out
    assert accounts._main(["disable", "pat@example.com"]) == 0
    assert accounts._main(["add", "pat@example.com", "Pat Lee", "attorney"]) == 1  # already there
    assert accounts._main(["log", "pat@example.com"]) == 0
    assert "disabled" in capsys.readouterr().out


# ---- creating an account from the sign-in page (D-058) ----

def test_a_listed_email_creates_its_own_password(hosted):
    accounts.add("pat@example.com", "Pat Lee", "employee")
    c = _client()
    r = c.post("/api/account/register", json={"email": " PAT@example.com", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["name"] == "Pat Lee"
    assert c.get("/api/me").json()["name"] == "Pat Lee"
    assert _client().post("/api/account/signin", json={"email": "pat@example.com", "password": PASSWORD}).status_code == 200
    assert "signed_up" in _events("pat@example.com")


def test_an_unlisted_email_cannot_create_an_account(hosted):
    r = _client().post("/api/account/register", json={"email": "stranger@example.com", "password": PASSWORD})
    assert r.status_code == 400 and "invite list" in r.json()["detail"]
    assert accounts.get_by_email("stranger@example.com") is None


def test_an_account_with_a_password_cannot_be_claimed_again(hosted):
    _invited("Pat Lee")
    r = _client().post("/api/account/register", json={"email": _email("Pat Lee"), "password": "someone else entirely"})
    assert r.status_code == 400 and "Sign in instead" in r.json()["detail"]
    assert _client().post("/api/account/signin", json={"email": _email("Pat Lee"), "password": PASSWORD}).status_code == 200


def test_disabled_accounts_and_weak_passwords_are_refused(hosted):
    accounts.add("pat@example.com", "Pat Lee", "employee")
    assert _client().post("/api/account/register", json={"email": "pat@example.com", "password": "short"}).status_code == 400
    accounts.disable("pat@example.com")
    assert _client().post("/api/account/register", json={"email": "pat@example.com", "password": PASSWORD}).status_code == 400


def test_signing_in_before_creating_a_password_says_what_to_do(hosted):
    accounts.add("pat@example.com", "Pat Lee", "employee")
    r = _client().post("/api/account/signin", json={"email": "pat@example.com", "password": PASSWORD})
    assert r.status_code == 401 and "Create account" in r.json()["detail"]
