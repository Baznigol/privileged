"""The Under the hood tab (D-049) states facts about the code. These tests keep them true."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import get_args

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import audit, gate
from app.destinations import load_destinations, tier_for
from app.config import get_policy, get_settings
from app.detector import llm, rules
from app.main import app
from app.models import ContentAssessment, Destination, ElementScores, Level, RuleId, Tier
from app.policy import content_level

PAGE = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text()
READINGS = json.loads(re.search(r'id="uh-reading-data">(.*?)</script>', PAGE, re.S).group(1))
TEXT = "A synthetic message with Quote AC-01 and Quote AC-03 in it."


def _policy_value(path: str):
    value = get_policy()
    for key in path.split("."):
        value = value[key]
    return value


@pytest.mark.parametrize("path, shown", re.findall(r'data-policy="([^"]+)">([^<]+)<', PAGE))
def test_policy_values_on_the_page_match_the_config(path, shown):
    value = _policy_value(path)
    assert (float(shown) == float(value)) if isinstance(value, (int, float)) else (shown == value)


@pytest.mark.parametrize("cell, shown", re.findall(r'data-matrix="([^"]+)"><span class="pill (\w+)"', PAGE))
def test_matrix_on_the_page_matches_the_config(cell, shown):
    assert _policy_value("matrix." + cell) == shown


def test_every_api_route_is_documented_and_none_is_invented():
    actual = {f"{m} {r.path}" for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/api/")
              for m in r.methods}
    assert set(re.findall(r'data-route="([^"]+)"', PAGE)) == actual


def test_every_rule_id_is_in_the_glossary():
    assert set(re.findall(r'data-term="([^"]+)"', PAGE)) == set(get_args(RuleId))


def test_every_log_column_is_listed():
    assert set(re.findall(r'data-col="([^"]+)"', PAGE)) == set(audit.COLUMNS)


def test_the_configured_environments_have_the_tiers_the_page_states():
    tiers = {i: tier_for(d).value for i, d in load_destinations().items()}
    assert tiers == {"consumer_sim": "exposed", "enterprise_no_counsel": "partial",
                     "counsel_workspace": "protected", "team_shared_space": "exposed"}


@pytest.mark.parametrize("kind, audience, counsel, tier", [
    ("enterprise", "need_to_know_internal", False, Tier.partial),
    ("enterprise", "need_to_know_internal", True, Tier.protected),
    ("enterprise", "privileged_circle", True, Tier.protected),
    ("enterprise", "broad_internal", True, Tier.partial),
    ("shared_workspace", "broad_internal", False, Tier.exposed),
])
def test_one_enterprise_contract_several_environments(kind, audience, counsel, tier):
    dest = Destination(id="x", label="x", type=kind, contractual_confidentiality=True, retention_days=0,
                       audience=audience, counsel_direction=counsel)
    assert tier_for(dest) == tier


def test_a_blocked_message_is_only_in_the_log_and_the_log_outlives_the_chat():
    client = TestClient(app)
    text = ("From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\n"
            "Privileged & Confidential\n\nMy advice is no. Uncapped indemnity exposes us to liability.")
    sid = client.post("/api/sessions").json()["id"]
    sent = client.post("/api/chat", json={"session_id": sid, "destination_id": "consumer_sim", "text": text}).json()
    assert sent["action_taken"] == "blocked" and not sent["sent"]
    assert client.get(f"/api/sessions/{sid}").json()["messages"] == []
    entries = [r for r in audit.rows(limit=100_000) if r["session_id"] == sid]
    assert [e["action_taken"] for e in entries] == ["blocked"] and entries[0]["content_sha256"] == audit.sha256(text)
    assert text not in audit.to_csv()

    client.delete(f"/api/sessions/{sid}")
    assert client.get(f"/api/sessions/{sid}").status_code == 404
    actions = {r["action_taken"] for r in audit.rows(limit=100_000) if r["session_id"] == sid}
    assert actions == {"blocked", "chat_deleted"}


def test_the_fingerprint_is_what_the_page_says():
    digest = audit.sha256("Hold the liability cap at 2x annual fees.")
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest != audit.sha256("Hold the liability cap at 3x annual fees.")
    assert "hashlib.sha256(text.encode(\"utf-8\")).hexdigest()" in PAGE
    assert "hashlib.sha256(text.encode(\"utf-8\")).hexdigest()" in Path(audit.__file__).read_text()


@pytest.mark.parametrize("case", READINGS, ids=[c["key"] for c in READINGS])
def test_worked_reading_examples_match_the_real_code(case, monkeypatch):
    monkeypatch.setenv("GATE_MODE", "full")
    monkeypatch.setenv("CLASSIFIER_PROVIDER", "ollama")
    get_settings.cache_clear()
    r = case["rules"]
    floor = ContentAssessment(scores=ElementScores(ac01=r["ac01"], ac02=r["ac02"], ac03=r["ac03"], wp01=r["wp01"]))
    monkeypatch.setattr(rules, "assess", lambda text: floor)
    script = iter(case["readings"])

    def fake(text, mode, version):
        reading = next(script)
        if reading.get("failed"):
            raise llm.DetectorError("scripted failure")
        evidence = [llm._Evidence(quote=f"Quote {e}", element=e) for e in reading["quoted"]]
        return llm._LLMScores(ac01=reading["ac01"], ac02=reading["ac02"], ac03=reading["ac03"], wp01=reading["wp01"],
                              markings=False, dual_purpose=False, third_party_present=False,
                              evidence=evidence, rationale="Scripted reading.")

    monkeypatch.setattr(llm, "_call_ollama", fake)
    # Run the readings in order, so each scripted reading is used exactly once.
    monkeypatch.setattr(llm, "ThreadPoolExecutor", _InlinePool)
    try:
        a = gate.assess_full(TEXT, "send")
    finally:
        get_settings.cache_clear()
    want = case["final"]
    s = a.assessment.scores
    assert (s.ac01, s.ac02, s.ac03, s.wp01) == pytest.approx((want["ac01"], want["ac02"], want["ac03"], want["wp01"]))
    level = Level.max(content_level(s, a.assessment.markings, a.assessment.dual_purpose, get_policy()), a.rules_level)
    assert level.value == want["level"]
    assert a.error is want.get("error", False)


class _Done:
    def __init__(self, fn, args, kwargs):
        try:
            self.value, self.exc = fn(*args, **kwargs), None
        except Exception as exc:  # noqa: BLE001 - re-raised by result(), like a real future
            self.value, self.exc = None, exc

    def result(self):
        if self.exc:
            raise self.exc
        return self.value


class _InlinePool:
    def __init__(self, max_workers=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def submit(self, fn, *args, **kwargs):
        return _Done(fn, args, kwargs)


def test_the_extension_section_lists_exactly_the_actions_the_server_logs():
    section = re.search(r'<section id="uh-extension">(.*?)</section>', PAGE, re.S).group(1)
    shown = set(re.findall(r"<code>(extension_[a-z_]+)</code>", section))
    source = (Path(__file__).resolve().parent.parent / "app" / "main.py").read_text()
    logged = set(re.findall(r'"(extension_(?:sent|held|blocked|cancelled|moved_to_privileged|[a-z_]+_sent))"', source))
    assert shown == logged


def test_the_extension_numbers_on_the_page_match_the_code():
    from app import accounts, main
    section = re.search(r'<section id="uh-extension">(.*?)</section>', PAGE, re.S).group(1)
    assert f"{accounts.CODE_MINUTES} minutes" in section
    assert main.HANDOFF_SECONDS == 300 and "five minutes" in section
    assert "/api/tags" in section and "/api/chat" in section
    assert "tags|chat" in (Path(__file__).resolve().parent.parent / "extension" / "background.js").read_text()
