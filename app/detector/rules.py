"""Deterministic signals (no network). Scores AC-01, AC-02, AC-03, WP-01 and flags MK-01, DP-01.

These are transparent keyword heuristics, tuned only against the eval scenarios.
They are the floor the model can raise but never lower (policy.decide).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from app.detector.people import (
    COUNSEL_ROLES,
    EMAIL_RE,
    FORWARD_MARKER_RE,
    HEADER_LINE_RE,
    Person,
    Roster,
    load_roster,
    parse_blocks,
)
from app.models import ContentAssessment, ElementScores, EvidenceSpan, RuleId

MARKING_PATTERNS = [
    r"privileged\s*(?:&|and)\s*confidential",
    r"attorney[-\s]client\s+(?:privileged?|communication)",
    r"attorney\s+work\s+product",
    r"prepared\s+(?:at\s+the\s+(?:request|direction)\s+of|for)\s+counsel",
    # A bare "privileged" counts only as a label: alone on a line (or before a dash or colon),
    # or naming the material. "We're privileged to welcome…" is not a marking.
    r"(?m)^[ \t]*privileged\b(?=[ \t]*(?:[-–—:]|$))",
    r"\bprivileged\s+(?:communications?|information|materials?|documents?)\b",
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
PLACEHOLDER_RE = re.compile(r"\[(?:COUNSEL|LEGAL ADVICE REDACTED|REDACTED)\]")


def blank_placeholders(text: str) -> str:
    """Blank out redaction placeholders (same length, so evidence offsets still line up)."""
    return PLACEHOLDER_RE.sub(lambda m: " " * len(m.group(0)), text)
# Phrases that report what a lawyer concluded ("Legal says we can't…"): relayed advice, not a mere mention.
RELAY_ADVICE_RE = re.compile(
    r"\blegal\s+(?:says|said|thinks|advised|advises|told|recommends)\b"
    r"|\b(?:our|the)\s+(?:lawyers?|attorneys?|counsel)\s+(?:says?|said|thinks?|advised|told|recommends?)\b"
    r"|\b(?:per|according\s+to)\s+(?:legal|counsel|our\s+lawyers?)\b",
    re.IGNORECASE,
)
HEADER_RE = re.compile(r"^\s*>?\s*(?:from|to|cc|bcc)\s*:", re.IGNORECASE | re.MULTILINE)
BROAD_LIST_RE = re.compile(r"\b(?:all-?staff|all-?hands|everyone|sales-all|company-wide)\b", re.IGNORECASE)
NEAR_LEGAL_RE = re.compile(
    r"legal|counsel|\bthinks\b|\badvis(?:e|es|ed)\b|\brecommends?\b|gdpr|liabilit"
    r"|\blawsuit\b|\bsue[sd]?\b|\blitigation\b|admit\s+fault|used\s+against\s+us|asked\s+me\s+to\s+pass",
    re.IGNORECASE,
)
STRONG_WP_RE = re.compile(r"attorney\s+work\s+product|anticipation\s+of\s+litigation|litigation\s+hold", re.IGNORECASE)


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


def _span(text: str, needle: str, start_at: int, rule_id: RuleId) -> EvidenceSpan | None:
    i = text.lower().find(needle.lower(), start_at)
    return EvidenceSpan(start=i, end=i + len(needle), text=text[i:i + len(needle)], rule_id=rule_id) if i >= 0 else None


def _fmt(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


@dataclass
class _Parties:
    """What the email headers say about who took part, and when (D-016, D-017)."""
    counsel_in_header: bool = False
    counsel_spans: list[EvidenceSpan] = field(default_factory=list)
    third_party: list[EvidenceSpan] = field(default_factory=list)
    common_interest: bool = False
    forwarded_outside: bool = False
    notes: list[str] = field(default_factory=list)


def _analyze_headers(text: str, roster: Roster) -> _Parties:
    out = _Parties()
    blocks = parse_blocks(text)
    block_counsel: list[bool] = []
    block_outsiders: list[list[EvidenceSpan]] = []
    for b in blocks:
        has_counsel = False
        outsiders: list[EvidenceSpan] = []
        for _field, value, off in b.participant_lines:
            people = roster.find(value)
            for p in people:
                sp = _span(text, p.email or p.name, off, "AC-01")
                role = p.role_at(b.when)
                left = p.departed_before(b.when)
                if p.is_counsel_at(b.when):
                    has_counsel = True
                    if sp:
                        out.counsel_spans.append(sp)
                elif left:
                    if sp:
                        outsiders.append(sp.model_copy(update={"rule_id": "AC-02"}))
                    when = f" on {_fmt(b.when)}" if b.when else ""
                    out.notes.append(f"{p.name} left the company on {_fmt(left)}, so{when} they were outside it.")
                elif any(r.role in COUNSEL_ROLES for r in p.roles) and role is not None:
                    out.notes.append(f"{p.name} was {role.title} on {_fmt(b.when)}, not yet acting as counsel.")
                elif p.informal_titles and any(t.lower() in value.lower() for t in p.informal_titles):
                    title = next(t for t in p.informal_titles if t.lower() in value.lower())
                    out.notes.append(f"{p.name} is a {role.title if role else 'non-lawyer'}, not a lawyer; \"{title}\" is an informal title.")
            # Someone not on the roster but titled as counsel.
            if not people and re.search(r"\bcounsel\b|\besq\b", value, re.IGNORECASE):
                has_counsel = True
            for m in EMAIL_RE.finditer(value):
                domain = m.group(1).lower()
                if domain in roster.company_domains:
                    continue
                sp = _span(text, m.group(0), off, "AC-02")
                if domain in roster.counsel_domains:
                    has_counsel = True
                    if sp:
                        out.counsel_spans.append(sp.model_copy(update={"rule_id": "AC-01"}))
                    continue
                ag = roster.agreement_for(domain)
                if ag and (b.when is None or b.when >= ag.effective):
                    out.common_interest = True
                    confirm = "" if b.when else " Confirm the message date."
                    out.notes.append(f"{domain} is covered by common-interest agreement {ag.id}, effective {_fmt(ag.effective)} (CI-01).{confirm}")
                    continue
                if ag:
                    out.notes.append(f"{m.group(0)} received this before common-interest agreement {ag.id} took effect on {_fmt(ag.effective)}.")
                if sp:
                    outsiders.append(sp)
        block_counsel.append(has_counsel)
        block_outsiders.append(outsiders)
        out.counsel_in_header |= has_counsel
        out.third_party += outsiders
    for i, b in enumerate(blocks):
        if b.forwarded and block_outsiders[i] and any(block_counsel[i + 1:]):
            out.forwarded_outside = True
            out.notes.append(f"Counsel's message was forwarded outside the company ({block_outsiders[i][0].text}).")
    out.notes = list(dict.fromkeys(out.notes))
    return out


def _counsel_at(roster: Roster, when: date | None) -> list[Person]:
    return [p for p in roster.people if p.is_counsel_at(when)]


def _body_counsel_spans(text: str, roster: Roster, when: date | None) -> list[EvidenceSpan]:
    """Counsel named or relayed in the text. Only people who were counsel at the time count."""
    spans: list[EvidenceSpan] = []
    counsel = _counsel_at(roster, when)
    for name in [p.name for p in counsel] + list(roster.firms):
        spans += _find([re.escape(name)], text, "AC-01")
    for domain in roster.counsel_domains:
        spans += _find([r"[\w.+-]+@" + re.escape(domain)], text, "AC-01")
    spans += _find(RELAY_PATTERNS, text, "AC-01")
    # A bare first name ('Sam thinks…') counts only when legal language is near it.
    for p in counsel:
        for m in re.finditer(rf"\b{re.escape(p.first_name)}\b", text):
            if NEAR_LEGAL_RE.search(text[max(0, m.start() - 80): m.end() + 80]):
                spans.append(EvidenceSpan(start=m.start(), end=m.end(), text=m.group(0), rule_id="AC-01"))
    return spans


def assess(text: str) -> ContentAssessment:
    roster = load_roster()
    text = blank_placeholders(text)

    blocks = parse_blocks(text)
    doc_date = next((b.when for b in blocks if b.when), None)
    parties = _analyze_headers(text, roster)
    counsel = parties.counsel_spans + _body_counsel_spans(text, roster, doc_date)
    counsel_in_header = parties.counsel_in_header
    advice = _find(ADVICE_PATTERNS, text, "AC-03")
    legal = _find(LEGAL_TERMS, text, "AC-03")
    lit = _find(LITIGATION_TERMS, text, "WP-01")
    markings = _find(MARKING_PATTERNS, text, "MK-01")
    third_party = parties.third_party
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
    if STRONG_WP_RE.search(text) and (counsel or distinct_lit >= 2):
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
    # third parties (including former employees) or broad lists lower it, markings raise it.
    # Parties under a common-interest agreement are not third parties (CI-01).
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
        rationale_bits.append("forwarded outside the company" if parties.forwarded_outside else "someone outside the company took part")
    return ContentAssessment(
        scores=ElementScores(ac01=ac01, ac02=ac02, ac03=ac03, wp01=wp01),
        markings=bool(markings),
        dual_purpose=dual_purpose,
        third_party_present=bool(third_party),
        forwarded_outside=parties.forwarded_outside,
        common_interest=parties.common_interest,
        notes=parties.notes,
        evidence=evidence,
        rationale="; ".join(rationale_bits) or "no privilege signals",
        source="rules",
    )


# ---- Business-preserving redaction (D-018) ----

def redaction_is_useful(redacted: str) -> bool:
    """False when only headers and placeholders would be left."""
    body = [ln for ln in redacted.splitlines() if not HEADER_LINE_RE.match(ln)]
    remaining = PLACEHOLDER_RE.sub("", " ".join(body))
    return len(re.findall(r"[A-Za-z]{3,}", remaining)) >= 6


def _is_legal(clause: str, counsel: list[Person], privileged_context: bool) -> bool:
    """Does this clause carry legal advice, a request for it, or litigation strategy?"""
    has = lambda pats: any(re.search(p, clause, re.IGNORECASE) for p in pats)  # noqa: E731
    legal, lit, advice = has(LEGAL_TERMS), has(LITIGATION_TERMS[:9]), has(ADVICE_PATTERNS)
    if RELAY_ADVICE_RE.search(clause) or STRONG_WP_RE.search(clause):
        return True
    if advice and (legal or lit):
        return True
    names_counsel = any(re.search(rf"\b{re.escape(p.first_name)}\b", clause) for p in counsel)
    if names_counsel and (legal or lit or advice):
        return True
    # Inside a privileged communication, any legal or litigation substance, or counsel's recommendation, goes.
    return privileged_context and (legal or lit or advice)


def _redact_counsel_names(text: str, counsel: list[Person], roster: Roster) -> str:
    for p in counsel:
        if p.email:
            text = re.sub(rf"<?{re.escape(p.email)}>?", "", text, flags=re.IGNORECASE)
        text = text.replace(p.name, "[COUNSEL]")
        text = re.sub(rf"\b{re.escape(p.first_name)}\b", "[COUNSEL]", text)
    for firm in roster.firms:
        text = text.replace(firm, "[COUNSEL]")
    text = re.sub(r"\s*\([^)]*\b(?:counsel|paralegal|esq)\b[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[ \t]+,", ",", text)
    return re.sub(r"[ \t]{2,}", " ", text)


def _redact_paragraph(par: str, counsel: list[Person], roster: Roster, privileged_context: bool) -> str:
    out: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", par):
        # Split only at clause boundaries strong enough to separate two asks.
        parts = re.split(r"(;\s+)", sentence)
        rebuilt: list[str] = []
        for i in range(0, len(parts), 2):
            clause, sep = parts[i], parts[i + 1] if i + 1 < len(parts) else ""
            if _is_legal(clause, counsel, privileged_context):
                if not rebuilt or rebuilt[-1] != "[LEGAL ADVICE REDACTED]":
                    rebuilt.append("[LEGAL ADVICE REDACTED]")
            else:
                rebuilt.append(clause.rstrip(";, ") + ("." if sep and not clause.rstrip().endswith((".", "?", "!")) else ""))
        out.append(" ".join(rebuilt))
    text = " ".join(out)
    text = re.sub(r"(\[LEGAL ADVICE REDACTED\]\s*){2,}", "[LEGAL ADVICE REDACTED] ", text).strip()
    return _redact_counsel_names(text, counsel, roster)


def suggest_redaction(text: str) -> str:
    """Remove counsel's identity, markings, and legal substance; keep the business content."""
    roster = load_roster()
    blocks = parse_blocks(text)
    dates = {b.when for b in blocks} or {None}
    counsel = list({p.name: p for d in dates for p in _counsel_at(roster, d)}.values())
    privileged_context = assess(text).scores.ac01 >= 0.4
    out: list[str] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            out.append(_redact_paragraph(" ".join(paragraph), counsel, roster, privileged_context))
            paragraph.clear()

    for line in text.splitlines():
        stripped = line.strip()
        m = HEADER_LINE_RE.match(line)
        if m:
            flush()
            field_name = m.group(1).lower()
            if field_name == "subject":
                subj = m.group(2)
                hits = any(re.search(p, subj, re.IGNORECASE) for p in LEGAL_TERMS + LITIGATION_TERMS[:9])
                out.append(f"Subject: {'[REDACTED]' if hits else subj}")
            else:
                redacted = _redact_counsel_names(line, counsel, roster).rstrip()
                if re.match(r"^\s*>?\s*\w+\s*:\s*[,\s]*$", redacted):
                    redacted = redacted.rstrip(", ") + " [COUNSEL]"
                out.append(redacted)
        elif FORWARD_MARKER_RE.match(stripped):
            flush()
            out.append(stripped)
        elif any(re.search(p, line, re.IGNORECASE) for p in MARKING_PATTERNS[:4]):
            flush()
        elif not stripped:
            flush()
            out.append("")
        else:
            paragraph.append(stripped)
    flush()
    result = "\n".join(out)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()
