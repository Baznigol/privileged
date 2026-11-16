"""Sessions and taint (TT-01).

Taint = highest privilege level of anything that entered the session, including
model outputs (derived content inherits the session's taint). It never clears
automatically; only a logged counsel release clears it.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.config import get_settings
from app.db import connect
from app import workspace
from app.models import ContextItem, Level, Message, Session


def _db():
    return connect(get_settings().db_path)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_session(title: str = "New chat") -> Session:
    sid = uuid.uuid4().hex[:12]
    _db().execute("INSERT INTO sessions (id, title, created_at, owner) VALUES (?, ?, ?, ?)",
                  (sid, title, _now(), workspace.current()))
    return get_session(sid)


def get_session(session_id: str) -> Session:
    cond, params = workspace.where()  # online, another person's chat is "not found"
    row = _db().execute(f"SELECT * FROM sessions WHERE id = ? AND {cond}", (session_id, *params)).fetchone()
    if row is None:
        raise KeyError(session_id)
    messages = [
        Message(role=m["role"], text=m["text"], destination_id=m["destination_id"], level=Level(m["level"]))
        for m in _db().execute("SELECT * FROM messages WHERE session_id = ? ORDER BY id", (session_id,))
    ]
    return Session(
        id=row["id"],
        title=row["title"],
        created_at=row["created_at"],
        taint=Level(row["taint"]),
        counsel_direction=bool(row["counsel_direction"]),
        attesting_attorney=row["attesting_attorney"],
        matter_id=row["matter_id"],
        safe_title=row["safe_title"],
        messages=messages,
        context=[
            ContextItem(id=c["id"], kind=c["kind"], title=c["title"], text=c["text"], level=Level(c["level"]))
            for c in _db().execute("SELECT * FROM context_items WHERE session_id = ? ORDER BY id", (session_id,))
        ],
    )


def list_sessions() -> list[Session]:
    backfill_safe_titles()
    cond, params = workspace.where()
    rows = _db().execute(f"SELECT id FROM sessions WHERE {cond} ORDER BY created_at DESC", params).fetchall()
    return [get_session(r["id"]) for r in rows]


def recent_user_turns(session: Session, n: int) -> list[str]:
    """What the user put into this chat, oldest first: instructions and context, then their messages."""
    return [c.text for c in session.context] + [m.text for m in session.messages if m.role == "user"][-n:]


def add_context(session_id: str, kind: str, title: str, text: str, level: Level, taint_level: Level) -> None:
    """Context entering the session taints it like any message (TT-01). Instructions are replaced, not stacked.

    `level` is the item's own content level (shown on its chip); `taint_level` is the verdict's level,
    which also reflects the rest of the chat and so can be higher.
    """
    session = get_session(session_id)
    if kind == "instructions":
        _db().execute("DELETE FROM context_items WHERE session_id = ? AND kind = 'instructions'", (session_id,))
    _db().execute(
        "INSERT INTO context_items (session_id, kind, title, text, level, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (session_id, kind, title, text, level.value, _now()),
    )
    _db().execute("UPDATE sessions SET taint = ? WHERE id = ?", (Level.max(session.taint, level, taint_level).value, session_id))
    if Level.max(session.taint, level, taint_level) != Level.none:
        refresh_safe_title(session_id)


def refresh_safe_title(session_id: str) -> None:
    """Describe the chat from everything the user put into it (D-027)."""
    from app.titles import describe

    s = get_session(session_id)
    text = "\n\n".join([c.text for c in s.context] + [m.text for m in s.messages if m.role == "user"])
    if text.strip():
        _db().execute("UPDATE sessions SET safe_title = ? WHERE id = ?", (describe(text), session_id))


def backfill_safe_titles() -> None:
    """Older privileged chats get a description the first time the list is loaded."""
    cond, params = workspace.where()
    rows = _db().execute(f"SELECT id FROM sessions WHERE taint != 'none' AND safe_title IS NULL AND {cond}", params).fetchall()
    for r in rows:
        refresh_safe_title(r["id"])


def remove_context(session_id: str, item_id: int) -> bool:
    """Removing context does not clear taint: what entered the chat already reached the model."""
    cur = _db().execute("DELETE FROM context_items WHERE session_id = ? AND id = ?", (session_id, item_id))
    return cur.rowcount > 0


def add_message(session_id: str, role: str, text: str, destination_id: str, level: Level) -> None:
    session = get_session(session_id)
    if role == "assistant":
        # Derived content inherits the session's taint.
        level = Level.max(level, session.taint)
    _db().execute(
        "INSERT INTO messages (session_id, role, text, destination_id, level, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (session_id, role, text, destination_id, level.value, _now()),
    )
    new_taint = Level.max(session.taint, level)
    _db().execute("UPDATE sessions SET taint = ? WHERE id = ?", (new_taint.value, session_id))
    if new_taint != Level.none:
        refresh_safe_title(session_id)
    if role == "user" and session.title == "New chat":
        _db().execute("UPDATE sessions SET title = ? WHERE id = ?", (_title_for(text), session_id))


def _title_for(text: str) -> str:
    """An email's Subject line if there is one, else the first line."""
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    subject = next((ln.split(":", 1)[1].strip() for ln in lines if ln.lower().startswith("subject:")), None)
    return ((subject or (lines[0] if lines else "")) or "New chat")[:48]


def set_counsel_direction(session_id: str, attorney: str, matter_id: str) -> None:
    _db().execute(
        "UPDATE sessions SET counsel_direction = 1, attesting_attorney = ?, matter_id = ? WHERE id = ?",
        (attorney, matter_id, session_id),
    )


def delete_session(session_id: str) -> None:
    """Remove a chat's messages, context and session row. The privilege log is kept (hashes only)."""
    db = _db()
    db.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
    db.execute("DELETE FROM context_items WHERE session_id = ?", (session_id,))
    db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


def release_taint(session_id: str) -> None:
    """Counsel release (caller must log it)."""
    _db().execute("UPDATE sessions SET taint = 'none' WHERE id = ?", (session_id,))
