"""Who is using the app, and what they may do (D-028, D-038).

Sign-in: the app opens as the default demo account (an employee). Switching to anyone else
on the roster takes one shared demo password (DEMO_PASSWORD; a real deployment would use
SSO). Signing in sets an HttpOnly session cookie; the server reads the person from it on
every request. Tests run with
AUTH_MODE=header and say who they are in an X-User header instead.
Online (HOSTED=true, D-056, D-057) everyone signs in to their own account (app/accounts.py)
instead. Each account has its own team (app/team.py): the owner adds attorneys and employees
and switches between them without a password, since they're all in the owner's own account.
Permissions are enforced on the server: only an attorney (current role) may confirm
counsel direction, release a chat, decide review items, or change the roster and keys.
"""

from __future__ import annotations

import hmac
import secrets
from datetime import datetime, timezone

from fastapi import HTTPException, Request

from app.config import get_settings
from app.db import connect

from app.detector.people import load_roster

DEFAULT_USER = "Tom Becker"  # a business user: the person most likely to paste into AI


def users() -> list[dict]:
    """Everyone currently at the company, with the role that decides their permissions."""
    out = []
    for p in load_roster().people:
        r = p.role_at(None)
        if r is None:
            continue  # former employees can't sign in
        role = "attorney" if r.role == "attorney" else "employee"
        out.append({"name": p.name, "title": r.title, "role": role})
    return out


SESSION_COOKIE = "privileged_session"


def _db():
    return connect(get_settings().db_path)


def find_user(login: str) -> dict | None:
    """A current roster member by name or email (case-insensitive)."""
    from app.detector.people import load_roster

    login = login.strip().lower()
    emails = {p.name: (p.email or "").lower() for p in load_roster().people}
    return next((u for u in users() if login in (u["name"].lower(), emails.get(u["name"], ""))), None)


def sign_in(login: str, password: str) -> tuple[dict, str]:
    """Check the shared demo password; returns (user, session token)."""
    user = find_user(login)
    # Compare in constant time, and give the same answer for a wrong name or a wrong password.
    ok = hmac.compare_digest(password.encode(), get_settings().demo_password.encode())
    if user is None or not ok:
        raise HTTPException(401, "That name or password isn't right.")
    token = secrets.token_urlsafe(32)
    _db().execute("INSERT INTO logins (token, name, created_at) VALUES (?, ?, ?)",
                  (token, user["name"], datetime.now(timezone.utc).isoformat(timespec="seconds")))
    return user, token


def sign_out(token: str | None) -> None:
    if token:
        _db().execute("DELETE FROM logins WHERE token = ?", (token,))


def user_for_token(token: str | None) -> dict | None:
    if not token:
        return None
    row = _db().execute("SELECT name FROM logins WHERE token = ?", (token,)).fetchone()
    # Someone who has since left the company is no longer a user, even with a live session.
    return next((u for u in users() if row and u["name"] == row["name"]), None)


def current_user(request: Request) -> dict:
    if get_settings().hosted:
        from app import access, team

        account = getattr(request.state, "account", None)
        if account is None:  # the gate lets no one through without one; this is a second lock
            raise HTTPException(401, "Sign in first.")
        person = team.acting_as(account, request.cookies.get(access.ACCOUNT_COOKIE))
        return {**person, "email": account["email"], "account": account["name"], "onboarded": account["onboarded"]}
    if get_settings().auth_mode == "header":
        name = request.headers.get("X-User", DEFAULT_USER).strip()
        match = next((u for u in users() if u["name"].lower() == name.lower()), None)
        if match is None:
            raise HTTPException(400, f"Unknown user: {name}")
        return match
    # Without a session you are the default demo account: an employee, the least-privileged role.
    # Anything an attorney may do needs signing in as one, with the password.
    user = user_for_token(request.cookies.get(SESSION_COOKIE))
    return user or next(u for u in users() if u["name"] == DEFAULT_USER)


def require_attorney(user: dict, action: str) -> None:
    if user["role"] != "attorney":
        raise HTTPException(403, f"Only an attorney can {action}. Ask a lawyer instead.")
