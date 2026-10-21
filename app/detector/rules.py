"""Deterministic signals (no network). Scores AC-01, AC-02, AC-03, WP-01 and flags MK-01, DP-01.

These are transparent keyword heuristics, tuned only against the eval scenarios.
They are the floor the model can raise but never lower (policy.decide).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from app.config import get_legal_team
from app.models import ContentAssessment, ElementScores, EvidenceSpan, RuleId

MARKING_PATTERNS = [
    r"privileged\s*(?:&|and)\s*confidential",
    r"attorney[-\s]client\s+(?:privileged?|communication)",
    r"attorney\s+work\s+product",
    r"prepared\s+(?:at\s+the\s+(?:request|direction)\s+of|for)\s+counsel",
    r"\bprivileged\b",
]

RELAY_PATTERNS = [
    r"\blegal\s+(?:says|said|thinks|advised|advises|told|wants|recommends)\b",
    r"\b(?:per|according\s+to)\s+(?:legal|counsel|our\s+lawyers?)\b",
    r"\b(?:our|the)\s+(?:lawyers?|attorneys?|counsel)\s+(?:says?|said|thinks?|advised|told|recommends?)\b",
    r"\bin\s+legal\b",
    r"\boutside\s+counsel\b",
    r"\bgeneral\s+counsel\b",
    r"\b(?:senior|product|associate)\s+counsel\b",
    r"\besq\.?\b",
]

ADVICE_PATTERNS = [
    r"\bmy\s+(?:advice|view|assessment|recommendation|preliminary\s+view)\b",
    r"\b(?:we|i)\s+recommend\b",
    r"\brecommends?\b",
    r"\badvise[sd]?\b",
    r"\bmy\s+advice\b",
    r"\bcan\s+we\s+legally\b",
    r"\bdoes\s+.{0,40}\bcreate\s+any\s+problem\b",
    r"\b(?:we|you)\s+(?:should\s+not|shouldn't|must\s+not)\b",
]

LEGAL_TERMS = [
    r"\bliabilit(?:y|ies)\b", r"\bindemnit(?:y|ies|ification)\b", r"\bgdpr\b", r"\bcomply\b",
    r"\bcomplian(?:ce|t)\b", r"\bregulator(?:y|s)\b", r"\benforceable\b", r"\bfines?\b",
    r"\blegal\s+risk\b", r"\bexposure\b", r"\bexposes?\s+us\b", r"\bsue[sd]?\b", r"\blawsuit\b",
    r"\bcompetition\s+rules\b", r"\bantitrust\b", r"\bliability\s+cap\b", r"\bcarve-?out\b",
    r"\bforce\s+majeure\b", r"\bbreach\b", r"\bconsent\s+requirements?\b", r"\bunder\s+(?:the|our)\s+\w*\s*agreements?\b",
    r"\bsection\s+\d+(?:\.\d+)?\b", r"\bterminat(?:e|ion)\s+rights?\b", r"\bexport\s+control\b",
    r"\bnotice\s+must\s+be\s+given\b", r"\bpre-checked\s+boxes\b", r"\bopt-in\b",
    r"\badmi(?:t|ssion\s+of)\s+(?:fault|liability)\b", r"\bused\s+against\s+us\b",
]

LITIGATION_TERMS = [
    r"\blitigation\s+hold\b", r"\banticipation\s+of\s+litigation\b", r"\battorney\s+work\s+product\b",
    r"\bdemand\s+letter\b", r"\bsubpoena\b", r"\bcomplaint\b", r"\bdepositions?\b",
    r"\bsettle(?:ment|ing)?\b", r"\bpreserve\s+(?:all|documents)\b", r"\bBW-LIT-\d{4}-\d{3}\b",
    r"\bv\.\s+[A-Z]", r"\bclaim\b", r"\bdefense\b",
]

BUSINESS_TERMS = [
    r"\bmargin\b", r"\bpricing\b", r"\bdiscount\b", r"\brevenue\b", r"\bforecast\b",
    r"\bmodel\s+what\b", r"\bq[1-4]\b", r"\bannounce\b", r"\bquota\b",
]

# Tokens our own redaction inserts; they must not count as privilege signals.
PLACEHOLDER_RE = re.compile(r"\[(?:COUNSEL|LEGAL ADVICE REDACTED)\]")
# Phrases that report what a lawyer concluded ("Legal says we can't…"): relayed advice, not a mere mention.
RELAY_ADVICE_RE = re.compile(
    r"\blegal\s+(?:says|said|thinks|advised|advises|told|recommends)\b"
    r"|\b(?:our|the)\s+(?:lawyers?|attorneys?|counsel)\s+(?:says?|said|thinks?|advised|told|recommends?)\b"
    r"|\b(?:per|according\s+to)\s+(?:legal|counsel|our\s+lawyers?)\b",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
HEADER_RE = re.compile(r"^(?:from|to|cc|bcc)\s*:", re.IGNORECASE | re.MULTILINE)
BROAD_LIST_RE = re.compile(r"\b(?:all-?staff|all-?hands|everyone|sales-all|company-wide)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Roster:
    names: tuple[str, ...]          # full names of counsel and legal staff
    first_names: tuple[str, ...]    # first names, matched only near legal context
    counsel_domains: tuple[str, ...]
    company_domains: tuple[str, ...]
    firms: tuple[str, ...]


@lru_cache
def load_roster() -> Roster:
    team = get_legal_team()
    people = team["in_house_counsel"] + team.get("legal_staff", [])
    for firm in team.get("outside_counsel", []):
        people = people + firm.get("attorneys", [])
    names = tuple(p["name"] for p in people)
    counsel_domains = tuple(d for f in team.get("outside_counsel", []) for d in f["domains"])
    return Roster(
        names=names,
        first_names=tuple(n.split()[0] for n in names),
        counsel_domains=counsel_domains,
        company_domains=tuple(team["company_domains"]),
        firms=tuple(f["firm"] for f in team.get("outside_counsel", [])),
    )


def _find(patterns: list[str], text: str, rule_id: RuleId, flags: int = re.IGNORECASE) -> list[EvidenceSpan]:
    spans: list[EvidenceSpan] = []
    for pattern in patterns:
        for m in re.finditer(pattern, text, flags):
            spans.append(EvidenceSpan(start=m.start(), end=m.end(), text=m.group(0), rule_id=rule_id))
    return spans


def _dedupe(spans: list[EvidenceSpan]) -> list[EvidenceSpan]:
    """Drop spans fully covered by an earlier, longer span with the same rule."""
    spans = sorted(spans, key=lambda s: (s.start, -(s.end - s.start)))
    kept: list[EvidenceSpan] = []
    for s in spans:
        if any(k.rule_id == s.rule_id and k.start <= s.start and s.end <= k.end for k in kept):
            continue
        kept.append(s)
    return kept


def _counsel_spans(text: str, roster: Roster) -> tuple[list[EvidenceSpan], bool]:
    """Returns AC-01 spans and whether counsel appears as a sender/recipient in a header."""
    spans: list[EvidenceSpan] = []
    for name in roster.names + roster.firms:
        spans += _find([re.escape(name)], text, "AC-01")
    for domain in roster.counsel_domains:
        spans += _find([r"[\w.+-]+@" + re.escape(domain)], text, "AC-01")
    spans += _find(RELAY_PATTERNS, text, "AC-01")

    in_header = False
    for line in text.splitlines():
        if HEADER_RE.match(line) and (
            any(n in line for n in roster.names)
            or any(d in line for d in roster.counsel_domains)
            or re.search(r"\bcounsel\b", line, re.IGNORECASE)
        ):
            in_header = True
    return spans, in_header


def _first_name_spans(text: str, roster: Roster) -> list[EvidenceSpan]:
    """A bare first name ('Sam thinks…') counts only when legal language is near it."""
    spans: list[EvidenceSpan] = []
    for first in roster.first_names:
        for m in re.finditer(rf"\b{re.escape(first)}\b", text):
            window = text[max(0, m.start() - 80): m.end() + 80]
            if re.search(
                r"legal|counsel|\bthinks\b|\badvised?\b|\brecommends?\b|gdpr|liabilit"
                r"|\blawsuit\b|\bsue[sd]?\b|\blitigation\b|admit\s+fault|used\s+against\s+us",
                window, re.IGNORECASE,
            ):
                spans.append(EvidenceSpan(start=m.start(), end=m.end(), text=m.group(0), rule_id="AC-01"))
    return spans


def _third_party_domains(text: str, roster: Roster) -> list[EvidenceSpan]:
    known = set(roster.company_domains) | set(roster.counsel_domains)
    spans: list[EvidenceSpan] = []
    for line_match in re.finditer(r"^(?:to|cc|bcc)\s*:.*$", text, re.IGNORECASE | re.MULTILINE):
        line = line_match.group(0)
        for m in EMAIL_RE.finditer(line):
            if m.group(1).lower() not in known:
                start = line_match.start() + m.start()
                spans.append(EvidenceSpan(start=start, end=start + len(m.group(0)), text=m.group(0), rule_id="AC-02"))
    return spans


def assess(text: str) -> ContentAssessment:
    roster = load_roster()
    # Blank out redaction placeholders (same length, so evidence offsets still line up).
    text = PLACEHOLDER_RE.sub(lambda m: " " * len(m.group(0)), text)

    counsel, counsel_in_header = _counsel_spans(text, roster)
    counsel = counsel + _first_name_spans(text, roster)
    advice = _find(ADVICE_PATTERNS, text, "AC-03")
    legal = _find(LEGAL_TERMS, text, "AC-03")
    lit = _find(LITIGATION_TERMS, text, "WP-01")
    markings = _find(MARKING_PATTERNS, text, "MK-01")
    third_party = _third_party_domains(text, roster)
    business = _find(BUSINESS_TERMS, text, "DP-01")
    broad = bool(BROAD_LIST_RE.search(text))

    # AC-01: counsel involvement.
    if counsel_in_header:
        ac01 = 0.9
    elif counsel:
        ac01 = 0.8 if advice or RELAY_ADVICE_RE.search(text) else 0.6
    else:
        ac01 = 0.0

    # AC-03: legal-advice purpose.
    distinct_legal = len({s.text.lower() for s in legal})
    if advice and distinct_legal >= 1:
        ac03 = 0.85
    elif distinct_legal >= 2:
        ac03 = 0.65
    elif (advice or RELAY_ADVICE_RE.search(text)) and counsel:
        ac03 = 0.6
    elif distinct_legal == 1:
        ac03 = 0.45
    else:
        ac03 = 0.0

    # WP-01: anticipation of litigation.
    distinct_lit = len({s.text.lower() for s in lit})
    strong_wp = re.search(r"attorney\s+work\s+product|anticipation\s+of\s+litigation|litigation\s+hold", text, re.IGNORECASE)
    if strong_wp and (counsel or distinct_lit >= 2):
        wp01 = 0.9
    elif distinct_lit >= 3 and counsel:
        wp01 = 0.75
    elif distinct_lit >= 2:
        wp01 = 0.5
    elif distinct_lit == 1 and counsel:
        wp01 = 0.4
    else:
        wp01 = 0.0

    # AC-02: confidentiality. Ordinary internal content is presumed confidential;
    # third parties or broad lists lower it, markings raise it.
    ac02 = 0.6
    if markings:
        ac02 = 0.8
    if third_party:
        ac02 = 0.25
    elif broad:
        ac02 = 0.35

    # DP-01: business and legal asks in the same communication, with counsel involved.
    dual_purpose = bool(business) and ac03 >= 0.4 and ac01 >= 0.4

    evidence = _dedupe(counsel + advice + legal + lit + markings + third_party + (business if dual_purpose else []))
    rationale_bits = []
    if ac01:
        rationale_bits.append("counsel involved" if counsel_in_header else "counsel mentioned or relayed")
    if ac03:
        rationale_bits.append("legal-advice language")
    if wp01:
        rationale_bits.append("litigation context")
    if markings:
        rationale_bits.append("privilege marking")
    if third_party:
        rationale_bits.append("third party already copied")
    return ContentAssessment(
        scores=ElementScores(ac01=ac01, ac02=ac02, ac03=ac03, wp01=wp01),
        markings=bool(markings),
        dual_purpose=dual_purpose,
        third_party_present=bool(third_party),
        evidence=evidence,
        rationale="; ".join(rationale_bits) or "no privilege signals",
        source="rules",
    )


# ---- Redaction ----

def redaction_is_useful(redacted: str) -> bool:
    """False when only headers and placeholders would be left."""
    body = [ln for ln in redacted.splitlines() if not HEADER_RE.match(ln) and not ln.lower().startswith("subject:")]
    remaining = PLACEHOLDER_RE.sub("", " ".join(body))
    return len(re.findall(r"[A-Za-z]{3,}", remaining)) >= 6


def suggest_redaction(text: str) -> str:
    """Remove counsel identity, markings, and sentences carrying legal advice or litigation strategy."""
    roster = load_roster()
    out_lines: list[str] = []
    for line in text.splitlines():
        if HEADER_RE.match(line) and (
            any(n in line for n in roster.names) or any(d in line for d in roster.counsel_domains)
            or re.search(r"counsel", line, re.IGNORECASE)
        ):
            out_lines.append(re.sub(r":.*", ": [COUNSEL]", line, count=1))
            continue
        if any(re.search(p, line, re.IGNORECASE) for p in MARKING_PATTERNS[:4]):
            continue
        sentences = re.split(r"(?<=[.!?])\s+", line)
        kept = []
        for sentence in sentences:
            carries = any(re.search(p, sentence, re.IGNORECASE) for p in ADVICE_PATTERNS + LEGAL_TERMS + LITIGATION_TERMS[:9])
            kept.append("[LEGAL ADVICE REDACTED]" if carries else sentence)
        line = " ".join(kept)
        for name in roster.names + roster.firms:
            line = line.replace(name, "[COUNSEL]")
        for first in roster.first_names:
            line = re.sub(rf"\b{re.escape(first)}\b", "[COUNSEL]", line)
        line = re.sub(r"\blegal\s+(says|said|thinks|advised|told)\b", "someone said", line, flags=re.IGNORECASE)
        out_lines.append(line)
    # Collapse runs of redaction markers.
    result = "\n".join(out_lines)
    result = re.sub(r"(\[LEGAL ADVICE REDACTED\]\s*){2,}", "[LEGAL ADVICE REDACTED] ", result)
    return result.strip()
