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
from app import workspace


def _db():
    return connect(get_settings().db_path)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create(*, kind: str, session_id: str, requester: str, assigned_to: str | None = None,
           destination_id: str | None = None, light: str | None = None, text: str = "", reason: str | None = None) -> dict:
    cur = _db().execute(
        """INSERT INTO reviews (created_at, session_id, kind, status, requester, assigned_to, destination_id, light, text, reason, owner)
           VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)""",
        (_now(), session_id, kind, requester, assigned_to, destination_id, light, text, reason, workspace.current()),
    )
    return get(cur.lastrowid)


def get(review_id: int) -> dict:
    cond, params = workspace.where()
    row = _db().execute(f"SELECT * FROM reviews WHERE id = ? AND {cond}", (review_id, *params)).fetchone()
    if row is None:
        raise KeyError(review_id)
    return dict(row)


def list_for(user: dict) -> list[dict]:
    """Attorneys see everything (pending first); employees see their own requests."""
    cond, params = workspace.where()  # online, only this account's workspace
    if user["role"] == "attorney":
        rows = _db().execute(
            f"SELECT * FROM reviews WHERE {cond} ORDER BY (status = 'pending') DESC, id DESC LIMIT 200", params).fetchall()
    else:
        rows = _db().execute(
            f"SELECT * FROM reviews WHERE requester = ? AND {cond} ORDER BY id DESC LIMIT 200", (user["name"], *params)).fetchall()
    return [dict(r) for r in rows]


def decide(review_id: int, *, status: str, reviewer: str, matter_id: str | None, note: str | None) -> dict:
    _db().execute(
        "UPDATE reviews SET status = ?, reviewer = ?, matter_id = ?, note = ?, decided_at = ? WHERE id = ?",
        (status, reviewer, matter_id, note, _now(), review_id),
    )
    return get(review_id)


def delete_for_session(session_id: str) -> None:
    _db().execute("DELETE FROM reviews WHERE session_id = ?", (session_id,))
