"""Privilege log. Stores hashes and metadata, never raw text (unless the local debug flag is on)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone

from app.config import get_settings
from app.db import connect
from app import workspace
from app.models import Verdict

COLUMNS = [
    "timestamp", "session_id", "destination_id", "light", "action_taken",
    "rule_ids", "element_scores", "attesting_attorney", "matter_id",
    "redaction_applied", "override_reason", "content_sha256", "model_note",
]


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def log(
    *,
    session_id: str,
    destination_id: str,
    verdict: Verdict | None,
    action_taken: str,
    text: str,
    attesting_attorney: str | None = None,
    matter_id: str | None = None,
    redaction_applied: bool = False,
    light: str | None = None,
    override_reason: str | None = None,
) -> None:
    settings = get_settings()
    connect(settings.db_path).execute(
        """INSERT INTO audit_log (timestamp, session_id, destination_id, light, action_taken, rule_ids,
           element_scores, attesting_attorney, matter_id, redaction_applied, content_sha256, raw_text, override_reason,
           model_note, owner)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            session_id,
            destination_id,
            light or (verdict.light.value if verdict else "n/a"),
            action_taken,
            " ".join(verdict.rule_ids) if verdict else "",
            json.dumps(verdict.element_scores) if verdict else "{}",
            attesting_attorney,
            matter_id,
            int(redaction_applied),
            sha256(text),
            text if settings.audit_raw_text_debug else None,
            override_reason,
            verdict.model_note if verdict else None,  # D-030 downgrade, log-safe (no content)
            workspace.current(),  # hosted mode: whose workspace (D-052); NULL locally
        ),
    )


def rows(limit: int = 500) -> list[dict]:
    cond, params = workspace.where()  # online, only this person's rows
    cur = connect(get_settings().db_path).execute(
        f"SELECT {', '.join(COLUMNS)} FROM audit_log WHERE {cond} ORDER BY id DESC LIMIT ?", (*params, limit)
    )
    return [dict(r) for r in cur.fetchall()]


def to_csv() -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS)
    writer.writeheader()
    for row in reversed(rows(limit=100_000)):
        writer.writerow(row)
    return buf.getvalue()
