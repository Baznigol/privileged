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
    matter_id TEXT,
    safe_title TEXT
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
CREATE TABLE IF NOT EXISTS context_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    kind TEXT NOT NULL,            -- 'instructions' | 'context'
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    level TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS logins (
    token TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    session_id TEXT NOT NULL,
    kind TEXT NOT NULL,          -- 'message' | 'override' | 'release'
    status TEXT NOT NULL,        -- 'pending' | 'approved' | 'declined' | 'reviewed'
    requester TEXT NOT NULL,
    assigned_to TEXT,
    destination_id TEXT,
    light TEXT,
    text TEXT NOT NULL DEFAULT '',
    reason TEXT,
    reviewer TEXT,
    matter_id TEXT,
    note TEXT,
    decided_at TEXT
);
CREATE TABLE IF NOT EXISTS accounts (       -- online only (D-056): the people Richard has let in
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    role TEXT NOT NULL,                  -- 'attorney' | 'employee'
    status TEXT NOT NULL,                -- 'invited' (no password yet) | 'active' | 'disabled'
    password_hash TEXT,                  -- scrypt; the password itself is never stored
    setup_sha256 TEXT,                   -- fingerprint of the one-time sign-up link
    setup_expires TEXT,
    created_at TEXT NOT NULL,
    activated_at TEXT,
    last_seen TEXT,
    profile_kind TEXT,                   -- the person's own answer on the welcome screen (D-061); NULL until then
    organization TEXT
);
CREATE TABLE IF NOT EXISTS account_sessions (
    token_sha256 TEXT PRIMARY KEY,       -- fingerprint of the sign-in cookie
    account_id TEXT NOT NULL REFERENCES accounts(id),
    created_at TEXT NOT NULL,
    acting_as TEXT                       -- the team member this sign-in is acting as (NULL: the owner)
);
CREATE TABLE IF NOT EXISTS team_members (   -- online only (D-057): the people an account's owner added
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    name TEXT NOT NULL,
    title TEXT NOT NULL,
    role TEXT NOT NULL,                  -- 'attorney' | 'employee'
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS extension_codes (  -- online only (D-062): one-time codes that connect the browser extension
    code_sha256 TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS account_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    account_id TEXT,
    email TEXT,
    event TEXT NOT NULL,                 -- 'account_added' | 'signed_in' | 'sign_in_failed' | 'signed_out' | ...
    ip TEXT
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
    raw_text TEXT,
    override_reason TEXT,
    model_note TEXT
);
"""

_local = threading.local()
_schema_lock = threading.Lock()
_ready: set[Path] = set()


def connect(path: Path) -> sqlite3.Connection:
    """One connection per thread (FastAPI runs sync endpoints in a thread pool).

    A single shared connection let concurrent requests interleave their reads, so a
    request could receive another query's row. WAL mode lets readers and a writer coexist.
    """
    conns = getattr(_local, "conns", None)
    if conns is None:
        conns = _local.conns = {}
    conn = conns.get(path)
    if conn is None:
        conn = sqlite3.connect(path, isolation_level=None, timeout=10)
        conn.row_factory = sqlite3.Row
        with _schema_lock:
            if path not in _ready:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(SCHEMA)
                # Older dev databases predate the override_reason column.
                cols = {r[1] for r in conn.execute("PRAGMA table_info(audit_log)")}
                if "override_reason" not in cols:
                    conn.execute("ALTER TABLE audit_log ADD COLUMN override_reason TEXT")
                if "model_note" not in cols:
                    conn.execute("ALTER TABLE audit_log ADD COLUMN model_note TEXT")
                scols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
                if "safe_title" not in scols:
                    conn.execute("ALTER TABLE sessions ADD COLUMN safe_title TEXT")
                # Hosted mode (D-052, D-056): each person's rows carry their account ID. NULL locally.
                for table in ("sessions", "reviews", "audit_log"):
                    if "owner" not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN owner TEXT")
                acols = {r[1] for r in conn.execute("PRAGMA table_info(accounts)")}
                for col in ("profile_kind", "organization"):
                    if col not in acols:
                        conn.execute(f"ALTER TABLE accounts ADD COLUMN {col} TEXT")
                if "acting_as" not in {r[1] for r in conn.execute("PRAGMA table_info(account_sessions)")}:
                    conn.execute("ALTER TABLE account_sessions ADD COLUMN acting_as TEXT")
                _ready.add(path)
        conns[path] = conn
    return conn
