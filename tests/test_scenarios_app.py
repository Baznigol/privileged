"""Every eval scenario, replayed through the app's own load/evaluate path, gives its expected light."""

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
SCENARIOS = client.get("/api/scenarios").json()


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
    assert verdict["light"] == d["expected_light"]
    assert verdict["trace"], "every verdict explains itself"
    if d["attestation"]:
        after = client.post("/api/chat", json={"session_id": sid, "destination_id": d["destination"],
                                               "text": d["input"], "attestation": d["attestation"]}).json()
        assert after["verdict"]["light"] == d["expected_light_after"]
