"""SQLite connection and schema."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    taint TEXT NOT NULL DEFAULT 'none',
    counsel_direction INTEGER NOT NULL DEFAULT 0,
    attesting_attorney TEXT,
    matter_id TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    destination_id TEXT NOT NULL,
    level TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    session_id TEXT NOT NULL,
    destination_id TEXT NOT NULL,
    light TEXT NOT NULL,
    action_taken TEXT NOT NULL,
    rule_ids TEXT NOT NULL,
    element_scores TEXT NOT NULL,
    attesting_attorney TEXT,
    matter_id TEXT,
    redaction_applied INTEGER NOT NULL DEFAULT 0,
    content_sha256 TEXT NOT NULL,
    raw_text TEXT
);
"""

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None
_conn_path: Path | None = None


def connect(path: Path) -> sqlite3.Connection:
    """One shared connection per database path (the demo is single-process)."""
    global _conn, _conn_path
    with _lock:
        if _conn is None or _conn_path != path:
            _conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            _conn.row_factory = sqlite3.Row
            _conn.executescript(SCHEMA)
            _conn_path = path
        return _conn
