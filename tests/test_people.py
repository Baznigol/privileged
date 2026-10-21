"""Roster roles and dates (D-016), header parsing and forwarding (D-017)."""

from datetime import date

from app.detector.people import load_roster, parse_blocks, parse_date
from app.detector.rules import assess, suggest_redaction


def person(name):
    return next(p for p in load_roster().people if p.name == name)


def test_parse_date_formats():
    assert parse_date("Date: February 12, 2025") == date(2025, 2, 12)
    assert parse_date("Sent: Wed, 9 Jul 2026 10:04") == date(2026, 7, 9)
    assert parse_date("Date: 2026-07-09") == date(2026, 7, 9)
    assert parse_date("Subject: no date here") is None


def test_role_changes_over_time():
    marcus = person("Marcus Okafor")
    assert not marcus.is_counsel_at(date(2025, 2, 12))
    assert marcus.is_counsel_at(date(2025, 6, 1))
    assert marcus.is_counsel_at(None)


def test_former_employee_and_informal_title():
    leo = person("Leo Marsh")
    assert leo.departed_before(date(2026, 6, 3)) == date(2026, 4, 30)
    assert leo.departed_before(date(2026, 3, 1)) is None
    assert not person("Nadia Brooks").is_counsel_at(None)
    assert person("Priya Venkataraman").is_counsel_at(None)  # legal staff act for counsel


def test_parse_blocks_marks_the_forwarding_message():
    text = ("From: Tom <t.becker@bramblewood.example>\nTo: g@kestrelsystems.example\nSubject: Fwd: x\n\nsee below\n\n"
            "---------- Forwarded message ---------\nFrom: Dana Ruiz <d.ruiz@bramblewood.example>\nTo: Tom\n\nadvice")
    blocks = parse_blocks(text)
    assert len(blocks) == 2 and blocks[0].forwarded and not blocks[1].forwarded


def test_informal_counsel_title_does_not_make_counsel():
    a = assess("From: Nadia Brooks (Deal Counsel) <n.brooks@bramblewood.example>\nTo: Tom\n\nMy recommendation is to accept the indemnity.")
    assert a.scores.ac01 == 0.0
    assert any("informal title" in n for n in a.notes)


def test_common_interest_covers_party_only_after_effective_date():
    after = assess("From: Lena Hartwell <l.hartwell@bramblewood.example>\nTo: i.farrow@holtbarrow.example\nDate: July 9, 2026\n\nOur assessment of the defense.")
    before = assess("From: Lena Hartwell <l.hartwell@bramblewood.example>\nTo: i.farrow@holtbarrow.example\nDate: March 18, 2026\n\nOur assessment of the defense.")
    assert after.common_interest and not after.third_party_present
    assert not before.common_interest and before.third_party_present


def test_redaction_keeps_business_clause_in_mixed_sentence():
    text = ("From: Rachel <r.lindqvist@bramblewood.example>\nTo: Dana Ruiz <d.ruiz@bramblewood.example>\n\n"
            "Owen, model the discount's effect on Q2 margin; Dana, tell me whether it violates competition rules.")
    red = suggest_redaction(text)
    assert "Q2 margin" in red and "competition rules" not in red and "Dana" not in red
