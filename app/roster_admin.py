"""Adding people to the roster and recording departures, from the app (D-037).

Additions go to config/roster_local.yaml, which load_roster() merges with
config/legal_team.yaml. The file is git-ignored: people added in the app may be real.
Departures close the person's current role on a date, so their history stays and the
detector still judges older messages by the role held then.
"""

from __future__ import annotations

import re
from datetime import date

import yaml

from app.detector import people

ROLES = {
    "attorney": "Attorney (in-house)",
    "outside_counsel": "Attorney (outside counsel)",
    "legal_staff": "Legal staff",
    "business": "Employee",
}
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RosterError(ValueError):
    """A person that can't be added, or a departure that can't be recorded."""


def _save(local: dict) -> None:
    people.LOCAL_ROSTER.write_text(yaml.safe_dump(local, sort_keys=False, allow_unicode=True))
    people.load_roster.cache_clear()


def _kind(p: people.Person, firms_by_name: dict[str, str]) -> str:
    r = p.role_at(None) or (p.roles[-1] if p.roles else None)
    if r is None:
        return "business"
    if r.role == "attorney" and p.name.lower() in firms_by_name:
        return "outside_counsel"
    return r.role


def list_people() -> list[dict]:
    """Everyone on the roster, current role first, with where the entry came from."""
    from app.config import get_legal_team

    team = get_legal_team()
    local = people.load_local_roster()
    firms = {a["name"].lower(): f["firm"] for f in team.get("outside_counsel", []) for a in f.get("attorneys", [])}
    firms |= {e["name"].lower(): e["firm"] for e in local["people"] if e.get("firm")}
    added = {e["name"].lower() for e in local["people"]}
    out = []
    for p in people.load_roster().people:
        current = p.role_at(None)
        last = current or max(p.roles, key=lambda r: r.end or date.max)
        out.append({
            "name": p.name, "email": p.email, "title": last.title, "kind": _kind(p, firms),
            "firm": firms.get(p.name.lower()), "since": (last.start.isoformat() if last.start else None),
            "left": None if current else (p.departed_before(None).isoformat() if p.departed_before(None) else None),
            "current": current is not None, "added_in_app": p.name.lower() in added,
        })
    return out


def add_person(*, name: str, title: str, kind: str, email: str | None = None, firm: str | None = None, start: str | None = None) -> dict:
    name, title = " ".join(name.split()), title.strip()
    email = (email or "").strip().lower() or None
    firm = (firm or "").strip() or None
    if kind not in ROLES:
        raise RosterError("Choose a role.")
    if len(name.split()) < 2:
        raise RosterError("Enter a first and last name.")
    if not title:
        raise RosterError("Enter a title.")
    if any(p.name.lower() == name.lower() for p in people.load_roster().people):
        raise RosterError(f"{name} is already on the roster.")
    if email and not _EMAIL_RE.match(email):
        raise RosterError("That email address doesn't look right.")
    if kind == "outside_counsel" and not firm:
        raise RosterError("Outside counsel need a firm.")
    start_date = date.fromisoformat(start) if start else date.today()
    entry = {"name": name, "title": title, "role": "attorney" if kind == "outside_counsel" else kind,
             "start": start_date.isoformat()}
    if email:
        entry["email"] = email
    if firm and kind == "outside_counsel":
        entry["firm"] = firm
    local = people.load_local_roster()
    local["people"].append(entry)
    _save(local)
    return next(p for p in list_people() if p["name"] == name)


def mark_left(name: str, *, end: str | None = None, by: str | None = None) -> dict:
    person = next((p for p in people.load_roster().people if p.name.lower() == name.strip().lower()), None)
    if person is None:
        raise RosterError(f"{name} isn't on the roster.")
    if person.role_at(None) is None:
        raise RosterError(f"{person.name} has already left.")
    if by and by.lower() == person.name.lower():
        raise RosterError("You can't mark yourself as having left.")
    end_date = date.fromisoformat(end) if end else date.today()
    started = person.role_at(None).start
    if started and end_date < started:
        raise RosterError(f"{person.name} started on {started.isoformat()}, so they can't have left before then.")
    local = people.load_local_roster()
    local["departures"] = [d for d in local["departures"] if d["name"].lower() != person.name.lower()]
    local["departures"].append({"name": person.name, "end": end_date.isoformat()})
    _save(local)
    return next(p for p in list_people() if p["name"] == person.name)
