"""Each online account's own team (D-057).

Online, every account is a small sandbox company. Its owner can add as many attorneys and
employees as they like, and switch between them to try both sides of the app: an employee
who is told "Review needed" and asks a lawyer, and the attorney who approves it. Switching
needs no password: they're all people in the owner's own account.

The team is private to the account, like its chats, reviews and privilege log. The owner
is always on it, with the role Richard gave the account, and can't be removed. Which person
the owner is acting as is remembered per sign-in (account_sessions.acting_as).

The detector still recognizes counsel from the fictional demo roster (config/legal_team.yaml),
which the guided tour and examples rely on. Team members are who you are in the app, not
who the privilege check recognizes in pasted emails.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from app.config import get_settings
from app.db import connect

ROLES = ("attorney", "employee")
MAX_MEMBERS = 50


class TeamError(ValueError):
    """A change to the team that can't be made, with a message fit to show the person."""


def _db():
    return connect(get_settings().db_path)


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _owner_person(account: dict) -> dict:
    return {"name": account["name"], "title": account["title"], "role": account["role"], "owner": True}


def members(account: dict) -> list[dict]:
    """Everyone on the account's team: the owner first, then the people they added."""
    rows = _db().execute("SELECT name, title, role FROM team_members WHERE account_id = ? ORDER BY id",
                         (account["id"],)).fetchall()
    return [_owner_person(account)] + [{**dict(r), "owner": False} for r in rows]


def add(account: dict, *, name: str, title: str, role: str) -> dict:
    name, title = " ".join(name.split()), " ".join(title.split())
    if role not in ROLES:
        raise TeamError("Choose attorney or employee.")
    if len(name.split()) < 2:
        raise TeamError("Enter a first and last name.")
    if not title:
        title = "Attorney" if role == "attorney" else "Employee"
    team = members(account)
    if any(p["name"].lower() == name.lower() for p in team):
        raise TeamError(f"{name} is already on your team.")
    if len(team) > MAX_MEMBERS:
        raise TeamError(f"A team can have up to {MAX_MEMBERS} people.")
    _db().execute("INSERT INTO team_members (account_id, name, title, role, created_at) VALUES (?, ?, ?, ?, ?)",
                  (account["id"], name, title[:120], role, datetime.now(timezone.utc).isoformat(timespec="seconds")))
    return next(p for p in members(account) if p["name"] == name)


def remove(account: dict, name: str) -> None:
    if name.strip().lower() == account["name"].lower():
        raise TeamError("You can't remove yourself from your own team.")
    cur = _db().execute("DELETE FROM team_members WHERE account_id = ? AND lower(name) = ?",
                        (account["id"], name.strip().lower()))
    if not cur.rowcount:
        raise TeamError(f"{name} isn't on your team.")


def acting_as(account: dict, session_token: str | None) -> dict:
    """The team member this sign-in is acting as (the owner unless they switched)."""
    team = members(account)
    row = _db().execute("SELECT acting_as FROM account_sessions WHERE token_sha256 = ?",
                        (_sha256(session_token or ""),)).fetchone()
    chosen = row["acting_as"] if row else None
    return next((p for p in team if chosen and p["name"] == chosen), team[0])


def act_as(account: dict, session_token: str, name: str) -> dict:
    person = next((p for p in members(account) if p["name"].lower() == name.strip().lower()), None)
    if person is None:
        raise TeamError(f"{name} isn't on your team.")
    _db().execute("UPDATE account_sessions SET acting_as = ? WHERE token_sha256 = ?",
                  (None if person["owner"] else person["name"], _sha256(session_token)))
    return person
