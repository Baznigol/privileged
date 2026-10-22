"""Turn counsel's review decisions into draft eval scenarios (D-030).

    python -m evals.harvest_reviews

Every approve or decline on the Reviews page is a labeled example: a lawyer looked at a
message the gate held and said whether it could go. This writes each one as a draft
scenario in evals/candidates/, marked `status: needs_attorney_confirmation`. The eval
runner only reads evals/scenarios/, so a draft counts only after an attorney checks it
and moves it there; the measurement never drifts on its own.

Drafts contain the message text, so evals/candidates/ is git-ignored. Synthetic data only.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

CANDIDATE_DIR = Path(__file__).resolve().parent / "candidates"


class _Dumper(yaml.SafeDumper):
    """Writes multi-line text as a `|` block, like the hand-written scenarios."""


_Dumper.add_representer(str, lambda d, v: d.represent_scalar("tag:yaml.org,2002:str", v, style="|" if "\n" in v else None))


def draft(review: dict) -> dict | None:
    """One decided review → a draft scenario, or None when it carries no label about the content."""
    if review["kind"] != "message" or review["status"] not in ("approved", "declined") or not review["text"]:
        return None
    s = {
        "id": f"C-{review['id']:04d}",
        "status": "needs_attorney_confirmation",
        "source_review": review["id"],
        "title": f"Review {review['id']}: {review['status']} by {review['reviewer']}",
        "destination": review["destination_id"],
        "session_history": [],
        "input": review["text"],
        "expected_light": review["light"],  # the gate held it; counsel agreed it needed a lawyer
        "expected_rules": [],
        "notes": f"Harvested from the Reviews page. Reviewer note: {review['note'] or '—'}",
    }
    if review["status"] == "approved" and review["matter_id"]:
        # Counsel approved under a matter: with that confirmation the message should go through.
        s["attestation"] = {"attorney": review["reviewer"], "matter_id": review["matter_id"]}
        s["expected_light_after"] = "green"
    return s


def main() -> int:
    from app.config import get_settings
    from app.db import connect

    rows = connect(get_settings().db_path).execute(
        "SELECT * FROM reviews WHERE status IN ('approved', 'declined') ORDER BY id").fetchall()
    CANDIDATE_DIR.mkdir(exist_ok=True)
    written = 0
    for row in rows:
        s = draft(dict(row))
        if s is None:
            continue
        path = CANDIDATE_DIR / f"{s['id']}.yaml"
        if path.exists():
            continue  # never overwrite a draft an attorney may be editing
        path.write_text(yaml.dump(s, Dumper=_Dumper, sort_keys=False, allow_unicode=True))
        written += 1
    print(f"{written} new draft scenario(s) in {CANDIDATE_DIR.relative_to(CANDIDATE_DIR.parent.parent)}. "
          "An attorney confirms each one before it moves to evals/scenarios/.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
