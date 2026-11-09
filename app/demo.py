"""Demo mode (D-051): the recording instance started by scripts/demo.sh.

The same app with its own database and roster file, so a take never touches the dev
chats. reset() puts it back to a fresh start between takes: no chats, no log, no
reviews, nobody signed in (so it opens as the default employee, Tom Becker).
"""

from __future__ import annotations

from app.config import get_settings
from app.db import connect
from app.detector import people

TABLES = ("messages", "context_items", "reviews", "audit_log", "logins", "sessions")


def reset() -> None:
    """Delete every row from the demo database and the people added during takes."""
    settings = get_settings()
    if not settings.demo_mode:
        raise RuntimeError("reset() runs only in demo mode")
    conn = connect(settings.db_path)
    with conn:
        for table in TABLES:  # children before sessions
            conn.execute(f"DELETE FROM {table}")
    people.LOCAL_ROSTER.unlink(missing_ok=True)
    people.load_roster.cache_clear()
