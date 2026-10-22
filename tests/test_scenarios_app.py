"""Every eval scenario, replayed through the app's own load/evaluate path, gives its expected light."""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
SCENARIOS = client.get("/api/scenarios").json()
# Some look-alikes need the model to clear them (D-030); their rules-only light is recorded with them.
SCENARIO_DIR = Path(__file__).resolve().parent.parent / "evals" / "scenarios"
RULES_ONLY = {d["id"]: d["rules_only_light"] for d in (yaml.safe_load(p.read_text()) for p in SCENARIO_DIR.glob("*.yaml"))
              if d.get("rules_only_light")}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario_replays_with_expected_light(scenario):
    d = client.post(f"/api/scenarios/{scenario['id']}/load").json()
    sid = d["session"]["id"]
    if d["action"] == "export":
        verdict = client.post(f"/api/sessions/{sid}/export",
                              json={"target_destination_id": d["export_target"], "text": d["input"]}).json()["verdict"]
    else:
        verdict = client.post("/api/evaluate", json={"session_id": sid, "destination_id": d["destination"],
                                                     "text": d["input"], "mode": "send"}).json()
    expected = d["expected_light"]
    if verdict["gate_mode"] == "rules_only":
        expected = RULES_ONLY.get(scenario["id"], expected)
    assert verdict["light"] == expected
    assert verdict["trace"], "every verdict explains itself"
    if d["attestation"]:
        after = client.post("/api/chat", json={"session_id": sid, "destination_id": d["destination"],
                                               "text": d["input"], "attestation": d["attestation"]},
                            headers={"X-User": d["attestation"]["attorney"]}).json()
        assert after["verdict"]["light"] == d["expected_light_after"]
