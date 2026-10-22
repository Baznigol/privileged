"""The counsel review queue (D-028).

Three kinds of item:
  message   an employee asks a lawyer to review a held message
  override  an employee sent a Yellow message anyway; a lawyer reviews it afterwards
  release   an employee asks a lawyer to release a chat marked privileged
Each is pending until an attorney decides it.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.config import get_settings
from app.db import connect


def _db():
    return connect(get_settings().db_path)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create(*, kind: str, session_id: str, requester: str, assigned_to: str | None = None,
           destination_id: str | None = None, light: str | None = None, text: str = "", reason: str | None = None) -> dict:
    cur = _db().execute(
        """INSERT INTO reviews (created_at, session_id, kind, status, requester, assigned_to, destination_id, light, text, reason)
           VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)""",
        (_now(), session_id, kind, requester, assigned_to, destination_id, light, text, reason),
    )
    return get(cur.lastrowid)


def get(review_id: int) -> dict:
    row = _db().execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if row is None:
        raise KeyError(review_id)
    return dict(row)


def list_for(user: dict) -> list[dict]:
    """Attorneys see everything (pending first); employees see their own requests."""
    if user["role"] == "attorney":
        rows = _db().execute(
            "SELECT * FROM reviews ORDER BY (status = 'pending') DESC, id DESC LIMIT 200").fetchall()
    else:
        rows = _db().execute(
            "SELECT * FROM reviews WHERE requester = ? ORDER BY id DESC LIMIT 200", (user["name"],)).fetchall()
    return [dict(r) for r in rows]


def decide(review_id: int, *, status: str, reviewer: str, matter_id: str | None, note: str | None) -> dict:
    _db().execute(
        "UPDATE reviews SET status = ?, reviewer = ?, matter_id = ?, note = ?, decided_at = ? WHERE id = ?",
        (status, reviewer, matter_id, note, _now(), review_id),
    )
    return get(review_id)


def delete_for_session(session_id: str) -> None:
    _db().execute("DELETE FROM reviews WHERE session_id = ?", (session_id,))
