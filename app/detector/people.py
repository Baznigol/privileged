"""Who is who, and when: the role- and date-aware roster (D-016) and email header parsing (D-017).

AC-01 depends on a person's role *at the time of the message*: a lawyer before they
joined, a business person with a legal-sounding nickname, and an employee who has left
are not counsel. Header parsing finds each message in a forwarded chain, with its own date.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from app.config import CONFIG_DIR, get_legal_team

COUNSEL_ROLES = {"attorney", "legal_staff"}

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
HEADER_LINE_RE = re.compile(r"^\s*>?\s*(from|to|cc|bcc|date|sent|subject)\s*:\s*(.*)$", re.IGNORECASE)
FORWARD_MARKER_RE = re.compile(r"^-{2,}\s*(?:forwarded message|original message)\s*-{2,}\s*$|^begin forwarded message:", re.IGNORECASE)
EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")


def _to_date(value) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def parse_date(text: str) -> date | None:
    """Dates as they appear in email headers: 2026-07-09, July 9, 2026, Wed, 9 Jul 2026."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})", text)
    if m and m[1][:3].lower() in MONTHS:
        return date(int(m[3]), MONTHS[m[1][:3].lower()], int(m[2]))
    m = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+(\d{4})", text)
    if m and m[2][:3].lower() in MONTHS:
        return date(int(m[3]), MONTHS[m[2][:3].lower()], int(m[1]))
    return None


@dataclass(frozen=True)
class RoleSpan:
    role: str
    title: str
    start: date | None
    end: date | None


@dataclass(frozen=True)
class Person:
    name: str
    email: str | None
    roles: tuple[RoleSpan, ...]
    informal_titles: tuple[str, ...] = ()

    @property
    def first_name(self) -> str:
        return self.name.split()[0]

    def role_at(self, when: date | None) -> RoleSpan | None:
        """The role held on `when` (or currently, if undated). None means not with the company then."""
        if when is None:
            current = [r for r in self.roles if r.end is None]
            return current[-1] if current else None
        for r in self.roles:
            if (r.start is None or r.start <= when) and (r.end is None or when <= r.end):
                return r
        return None

    def is_counsel_at(self, when: date | None) -> bool:
        r = self.role_at(when)
        return r is not None and r.role in COUNSEL_ROLES

    def departed_before(self, when: date | None) -> date | None:
        """The departure date if this person had left by `when` (or has left, if undated)."""
        ends = [r.end for r in self.roles if r.end is not None]
        if not ends or any(r.end is None for r in self.roles):
            return None
        last = max(ends)
        return last if when is None or when > last else None


@dataclass(frozen=True)
class Agreement:
    id: str
    domains: tuple[str, ...]
    effective: date


@dataclass(frozen=True)
class Roster:
    people: tuple[Person, ...]
    company_domains: tuple[str, ...]
    counsel_domains: tuple[str, ...]
    firms: tuple[str, ...]
    agreements: tuple[Agreement, ...]

    def find(self, line: str) -> list[Person]:
        """People named or addressed on a line (email first, then full name)."""
        low = line.lower()
        return [p for p in self.people if (p.email and p.email.lower() in low) or p.name.lower() in low]

    def agreement_for(self, domain: str) -> Agreement | None:
        return next((a for a in self.agreements if domain.lower() in a.domains), None)


def _roles(entry: dict, default_role: str) -> tuple[RoleSpan, ...]:
    raw = entry.get("roles") or [{"role": default_role, "title": entry.get("title", "")}]
    return tuple(RoleSpan(r["role"], r.get("title", ""), _to_date(r.get("start")), _to_date(r.get("end"))) for r in raw)


# People added in the app (D-037); git-ignored. PP_ROSTER_LOCAL redirects it (tests use a temp file).
LOCAL_ROSTER = Path(os.environ.get("PP_ROSTER_LOCAL", CONFIG_DIR / "roster_local.yaml"))


def load_local_roster() -> dict:
    """People added in the app and departures recorded there. Empty if none."""
    if not LOCAL_ROSTER.exists():
        return {"people": [], "departures": []}
    raw = yaml.safe_load(LOCAL_ROSTER.read_text()) or {}
    return {"people": raw.get("people") or [], "departures": raw.get("departures") or []}


def _with_departure(person: Person, end: date) -> Person:
    """Close the person's current role on `end`; earlier roles are untouched."""
    roles = tuple(RoleSpan(r.role, r.title, r.start, end) if r.end is None else r for r in person.roles)
    return Person(person.name, person.email, roles, person.informal_titles)


@lru_cache
def load_roster() -> Roster:
    team = get_legal_team()
    local = load_local_roster()
    people: list[Person] = []
    for section, default in (("in_house_counsel", "attorney"), ("legal_staff", "legal_staff"), ("business_people", "business")):
        for e in team.get(section, []):
            people.append(Person(e["name"], e.get("email"), _roles(e, default), tuple(e.get("informal_titles", []))))
    for firm in team.get("outside_counsel", []):
        for a in firm.get("attorneys", []):
            people.append(Person(a["name"], a.get("email"), _roles(a, "attorney")))
    # People added in the app. Outside counsel bring their firm and email domain with them.
    extra_firms: list[str] = []
    extra_domains: list[str] = []
    for e in local["people"]:
        people.append(Person(e["name"], e.get("email"), (RoleSpan(e["role"], e.get("title", ""), _to_date(e.get("start")), _to_date(e.get("end"))),)))
        if e.get("firm"):
            extra_firms.append(e["firm"])
            if e.get("email") and "@" in e["email"]:
                extra_domains.append(e["email"].split("@", 1)[1].lower())
    ends = {d["name"].lower(): _to_date(d["end"]) for d in local["departures"]}
    people = [_with_departure(p, ends[p.name.lower()]) if p.name.lower() in ends else p for p in people]
    ci_path = CONFIG_DIR / "common_interest.yaml"
    raw_ci = yaml.safe_load(ci_path.read_text()).get("agreements", []) if ci_path.exists() else []
    agreements = tuple(Agreement(a["id"], tuple(d.lower() for d in a["domains"]), _to_date(a["effective_date"])) for a in raw_ci)
    return Roster(
        people=tuple(people),
        company_domains=tuple(team["company_domains"]),
        counsel_domains=tuple(dict.fromkeys([d for f in team.get("outside_counsel", []) for d in f["domains"]] + extra_domains)),
        firms=tuple(dict.fromkeys([f["firm"] for f in team.get("outside_counsel", [])] + extra_firms)),
        agreements=agreements,
    )


# ---- email headers ----

@dataclass
class HeaderBlock:
    """One message in a (possibly forwarded) chain."""
    start: int                     # character offset of the block's first header line
    lines: list[tuple[str, str, int]]  # (field, value, offset of the line)
    forwarded: bool = False        # this message forwards the next one
    when: date | None = None

    def field(self, name: str) -> list[tuple[str, int]]:
        return [(v, off) for f, v, off in self.lines if f == name]

    @property
    def participant_lines(self) -> list[tuple[str, str, int]]:
        return [(f, v, off) for f, v, off in self.lines if f in ("from", "to", "cc", "bcc")]


def parse_blocks(text: str) -> list[HeaderBlock]:
    blocks: list[HeaderBlock] = []
    current: HeaderBlock | None = None
    pending_forward = False
    offset = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        m = HEADER_LINE_RE.match(line)
        if FORWARD_MARKER_RE.match(stripped):
            if blocks:
                blocks[-1].forwarded = True
            pending_forward = True
            current = None
        elif m:
            field = m.group(1).lower()
            if current is None or (field == "from" and any(f == "from" for f, _, _ in current.lines)):
                current = HeaderBlock(start=offset, lines=[])
                if pending_forward and len(blocks) >= 1:
                    blocks[-1].forwarded = True
                pending_forward = False
                blocks.append(current)
            current.lines.append((field, m.group(2), offset))
            if field in ("date", "sent"):
                current.when = parse_date(m.group(2))
            if field == "subject" and re.match(r"\s*(fwd?|fw)\s*:", m.group(2), re.IGNORECASE):
                current.forwarded = True
        elif stripped:
            current = None
        offset += len(line)
    return blocks
