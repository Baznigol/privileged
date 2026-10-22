"""Privilege-log-style descriptions for chats (D-027).

A chat's title is taken from what was pasted, so it can reveal privileged content.
For chats that contain privileged material we show a description in the style of a
privilege log entry instead: what kind of material it is and what matter or subject
it concerns, without revealing the advice itself. Deterministic: no model call.
"""

from __future__ import annotations

import re

from app.config import get_legal_team
from app.detector.rules import RELAY_ADVICE_RE, STRONG_WP_RE, assess

# Subject areas, checked in order; the first match wins.
SUBJECTS = [
    (r"\bsettle|\blawsuit\b|\bsue[sd]?\b|\bclaim\b|demand letter|deposition|litigation", "a dispute"),
    (r"\bgdpr\b|\bconsent\b|privacy|personal data|location tracking", "data privacy"),
    (r"export (?:control|license)|\bexport\b[\s\S]{0,120}\blicen", "export controls"),
    (r"non-?compete|offer letter|\bemploy|\bhr\b|terminated employee", "employment"),
    (r"competition rules|antitrust|\bdiscount\b|pricing", "pricing and competition"),
    (r"indemn|liabilit|\bcontract\b|agreement|clause|renewal|\bterms\b", "contract terms"),
]


def _matter(text: str) -> str | None:
    """A matter from the roster whose lead word appears in the text (e.g. 'Kestrel', 'Halvorsen')."""
    for m in get_legal_team().get("matters", []):
        name = m["name"].split(" (")[0]
        lead = name.split()[0]
        if len(lead) > 2 and re.search(rf"\b{re.escape(lead)}\b", text):
            return m.get("short", name)
    return None


def describe(text: str) -> str:
    """'<kind of material> · <matter or subject>' without quoting the content."""
    a = assess(text)
    s = a.scores
    if s.wp01 >= 0.7 or STRONG_WP_RE.search(text):
        kind = "Litigation work product"
    elif RELAY_ADVICE_RE.search(text):
        kind = "Relayed legal advice"
    elif s.ac01 >= 0.7 and s.ac03 >= 0.6:
        kind = "Counsel's advice"
    elif s.ac01 >= 0.4:
        kind = "Discussion with counsel"
    elif a.markings:
        kind = "Marked privileged"
    else:
        kind = "Legal discussion"
    topic = _matter(text)
    if not topic:
        low = text.lower()
        topic = next((label for pattern, label in SUBJECTS if re.search(pattern, low)), "a legal matter")
    return f"{kind} · {topic}"
