"""v2 checking algorithm (D-030): evidence check, several readings, bounded downgrade.

The model is faked: each test scripts what the readings say. No network.
"""

from __future__ import annotations

import itertools
import threading

import pytest

from app import gate
from app.config import get_policy, get_settings
from app.detector import llm
from app.models import Level

FIVE_K = ("Lena Hartwell is organizing the Bramblewood charity 5K on Saturday morning. "
          "Sign up on the intranet by Friday and grab a free shirt.")
LUNCH_LABEL = ("PRIVILEGED & CONFIDENTIAL\n\nTeam offsite logistics: bus leaves the Raleigh office at 8:15 on Dec 4. "
               "Lunch is at the lakeside pavilion.")
ADVICE = ("From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\n"
          "Privileged & Confidential\n\nMy advice is no. Uncapped indemnity exposes us to liability.")


def reading(ac01=0.0, ac02=0.6, ac03=0.0, wp01=0.0, markings=False, dual=False, evidence=(), rationale="Event logistics."):
    return llm._LLMScores(ac01=ac01, ac02=ac02, ac03=ac03, wp01=wp01, markings=markings, dual_purpose=dual,
                          third_party_present=False, evidence=[llm._Evidence(quote=q, element=e) for q, e in evidence],
                          rationale=rationale)


NONE = reading()


@pytest.fixture
def model(monkeypatch):
    """Turn on the model path (a local classifier) and script its readings."""
    monkeypatch.setenv("GATE_MODE", "full")
    monkeypatch.setenv("CLASSIFIER_PROVIDER", "ollama")
    get_settings.cache_clear()
    lock = threading.Lock()
    script: dict = {"readings": itertools.repeat(NONE)}

    def fake(text, mode, version):
        with lock:
            r = next(script["readings"])
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(llm, "_call_ollama", fake)

    def set_readings(*readings):
        script["readings"] = iter(readings)

    yield set_readings
    get_settings.cache_clear()


def send(text, history=(), dest="consumer_sim"):
    return gate.evaluate(text=text, destination_id=dest, session_taint=Level.none, counsel_direction=False,
                         history_user_turns=list(history), mode="send")


def test_policy_runs_v2_with_three_readings_at_send_and_one_live():
    det = get_policy()["detector"]
    assert det["algorithm"] == "v2" and det["runs_send"] == 3 and det["runs_live"] == 1
    assert det["downgrade"]["enabled"] and det["downgrade"]["min_runs"] == 3


# ---- evidence check ----

def test_scores_without_a_supporting_quote_are_capped_at_the_floor():
    out = reading(ac01=0.9, ac03=0.8, wp01=0.9, markings=True, evidence=[("My advice is no", "AC-03")])
    spans = llm._locate(ADVICE, out.evidence)
    checked, notes = llm.check_evidence(out, spans, floor=0.4)
    assert checked.ac03 == 0.8           # quoted, kept
    assert checked.ac01 == 0.4 and checked.wp01 == 0.4  # can ask for a look, can't make it likely
    assert checked.markings is False
    assert len(notes) == 3


def test_a_quote_that_is_not_in_the_text_does_not_count():
    out = reading(ac01=0.9, evidence=[("Sam from Legal", "AC-01")])
    checked, _ = llm.check_evidence(out, llm._locate(FIVE_K, out.evidence), floor=0.4)
    assert checked.ac01 == 0.4


def test_an_unquoted_catch_still_gets_a_human_look(model):
    # S-060: the rules miss a first-name request to counsel. A reading that flags it without a
    # quote must not be thrown away, or v2 would miss what v1 catches.
    text = "Dana, looping you in on the Kestrel renewal thread. Their redlines are attached; can you take a look?"
    unquoted = reading(ac01=0.9, ac03=0.7, evidence=[("can you take a look", "AC-03")])
    model(unquoted, unquoted, unquoted)
    assert send(text).light.value == "yellow"


def test_an_unquoted_reading_cannot_make_it_red(model):
    hallucinated = reading(ac01=1.0, ac03=1.0, ac02=0.9)
    model(hallucinated, hallucinated, hallucinated)
    assert send("Can you tidy up these sprint notes for Thursday?").light.value == "yellow"


# ---- combining readings ----

def test_unanimous_readings_use_the_median():
    runs = [llm._assessment(reading(ac03=v), [], []) for v in (0.1, 0.3, 0.2)]
    combined, levels = gate.combine_runs(runs, get_policy())
    assert levels == [Level.none] * 3 and combined.scores.ac03 == 0.2


def test_split_readings_use_the_most_cautious_one():
    runs = [llm._assessment(reading(ac01=v, ac02=c), [], []) for v, c in ((0.9, 0.8), (0.1, 0.3), (0.2, 0.6))]
    combined, levels = gate.combine_runs(runs, get_policy())
    assert len(set(levels)) > 1
    assert combined.scores.ac01 == 0.9 and combined.scores.ac02 == 0.3  # max, but confidentiality takes the min
    assert any("disagreed" in n for n in combined.notes)


# ---- the bounded downgrade ----

def test_lawyer_mentioned_socially_is_downgraded_to_green(model):
    model(NONE, NONE, NONE)
    v = send(FIVE_K)
    assert v.light.value == "green" and v.privilege_level == Level.none
    assert v.model_runs == 3 and v.model_agreement is True
    assert v.model_note.startswith("possible → none") and "Lena" not in v.model_note  # log-safe: no content
    assert any("Bounded downgrade" in t for t in v.trace)


def test_rules_alone_hold_the_same_message():
    assert send(FIVE_K).light.value == "yellow"  # the model path is off without the fixture


def test_no_downgrade_when_one_reading_disagrees(model):
    model(NONE, NONE, reading(ac01=0.6, evidence=[("Lena Hartwell", "AC-01")]))
    v = send(FIVE_K)
    assert v.light.value == "yellow" and v.model_note is None and v.model_agreement is False


def test_no_downgrade_when_a_reading_failed(model):
    model(NONE, NONE, llm.DetectorError("timeout"))
    v = send(FIVE_K)
    assert v.light.value == "yellow" and v.model_note is None and not v.detector_error


def test_no_downgrade_without_a_rationale(model):
    blank = reading(rationale=" ")
    model(blank, blank, blank)
    assert send(FIVE_K).light.value == "yellow"


def test_a_label_always_gets_a_human_look(model):
    model(NONE, NONE, NONE)
    v = send(LUNCH_LABEL)
    assert v.light.value == "yellow" and v.model_note is None  # S-007 policy: labels are never downgraded


def test_likely_is_never_lowered(model):
    model(NONE, NONE, NONE)
    v = send(ADVICE)
    assert v.light.value == "red" and v.model_note is None


def test_live_checks_never_downgrade(model):
    model(NONE)
    v = gate.evaluate(text=FIVE_K, destination_id="consumer_sim", session_taint=Level.none,
                      counsel_direction=False, history_user_turns=[], mode="live")
    assert v.light.value == "yellow" and v.model_runs == 1


def test_two_of_three_failed_readings_fail_safe_to_yellow(model):
    model(NONE, llm.DetectorError("x"), llm.DetectorError("y"))
    v = send("Can you tidy up these sprint notes for Thursday?")
    assert v.detector_error and v.light.value == "yellow"


def test_window_does_not_undo_a_downgrade_but_still_catches_new_advice(model):
    model(NONE, NONE, NONE)
    assert send(FIVE_K, history=["Can you make the reminder upbeat?"]).light.value == "green"
    model(NONE, NONE, NONE)
    split = ["Legal says we can't ship the Mesh 4 in the EU next month.",
             "Sam thinks it doesn't meet GDPR consent requirements and could expose us to fines."]
    assert send(FIVE_K, history=split).light.value != "green"


def test_v1_keeps_the_rules_as_a_strict_floor(model, monkeypatch):
    monkeypatch.setitem(get_policy()["detector"], "algorithm", "v1")
    model(NONE)
    v = send(FIVE_K)
    assert v.light.value == "yellow" and v.model_runs == 1 and v.model_note is None


def test_downgrade_is_written_to_the_privilege_log(model, tmp_path, monkeypatch):
    from app import audit

    monkeypatch.setenv("PP_DB_PATH", str(tmp_path / "log.db"))
    get_settings.cache_clear()
    model(NONE, NONE, NONE)
    v = send(FIVE_K)
    audit.log(session_id="s", destination_id="consumer_sim", verdict=v, action_taken="sent", text=FIVE_K)
    row = audit.rows()[0]
    assert row["model_note"] == v.model_note and "Lena" not in audit.to_csv()


def test_model_never_sees_redaction_placeholders(model, monkeypatch):
    """Our own placeholders are not privilege signals for the model either (D-015, D-046)."""
    seen = []
    monkeypatch.setattr(llm, "_call_ollama", lambda text, mode, version: seen.append(text) or NONE)
    send("From: [COUNSEL]\n\n[LEGAL ADVICE REDACTED]\n\nThe QBR moved to Thursday at 2pm.")
    assert seen and not any("[" in t for t in seen)
