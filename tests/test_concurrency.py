"""Regression: concurrent requests must not read each other's rows (shared-connection bug, 2026-10-21)."""

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_concurrent_evaluate_compare_and_chat_stay_consistent():
    sid = client.post("/api/sessions").json()["id"]
    body = {"session_id": sid, "destination_id": "consumer_sim", "text": "Make an agenda for Thursday.", "mode": "live"}

    def hit(i: int) -> int:
        path = ["/api/evaluate", "/api/compare", "/api/chat"][i % 3]
        return client.post(path, json=body).status_code

    with ThreadPoolExecutor(max_workers=12) as pool:
        codes = list(pool.map(hit, range(60)))
    assert codes.count(200) == 60, codes
    assert client.get(f"/api/sessions/{sid}").json()["taint"] == "none"
