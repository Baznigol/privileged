"""Who is using the app, and what they may do (D-028).

DEMO IDENTITY ONLY: the browser says who it is in an X-User header, chosen from the
fictional roster. A real deployment would use SSO. Permissions are still enforced on
the server, so the rules themselves are real: only an attorney (current role) may
confirm counsel direction, release a chat, or decide review items.
"""

from __future__ import annotations

from fastapi import HTTPException, Request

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


def current_user(request: Request) -> dict:
    name = request.headers.get("X-User", DEFAULT_USER).strip()
    match = next((u for u in users() if u["name"].lower() == name.lower()), None)
    if match is None:
        raise HTTPException(400, f"Unknown user: {name}")
    return match


def require_attorney(user: dict, action: str) -> None:
    if user["role"] != "attorney":
        raise HTTPException(403, f"Only an attorney can {action}. Ask a lawyer instead.")
