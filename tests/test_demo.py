"""Demo mode (D-051): the recording instance can be reset; the dev app cannot."""

from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import connect
from app.detector import people
from app.main import app

client = TestClient(app)


def test_reset_is_refused_outside_demo_mode():
    assert get_settings().demo_mode is False
    assert client.get("/api/config").json()["demo_mode"] is False
    assert client.post("/api/demo/reset").status_code == 404


def test_reset_wipes_the_demo_database_only(tmp_path, monkeypatch):
    dev_db = get_settings().db_path
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("PP_DB_PATH", str(tmp_path / "demo.db"))
    monkeypatch.setattr(people, "LOCAL_ROSTER", tmp_path / "demo_roster_local.yaml")
    get_settings.cache_clear()
    try:
        assert client.get("/api/config").json()["demo_mode"] is True
        sid = client.post("/api/sessions").json()["id"]
        client.post("/api/chat", json={"session_id": sid, "destination_id": "consumer_sim", "text": "Lunch at noon?"})
        (tmp_path / "demo_roster_local.yaml").write_text("people: []\n")
        demo_db = connect(tmp_path / "demo.db")
        assert demo_db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] > 0

        assert client.post("/api/demo/reset").json() == {"ok": True}

        for table in ("sessions", "messages", "audit_log", "reviews", "logins", "context_items"):
            assert demo_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
        assert not (tmp_path / "demo_roster_local.yaml").exists()
        assert client.get(f"/api/sessions/{sid}").status_code == 404
    finally:
        monkeypatch.undo()  # restore the environment before re-reading settings
        get_settings.cache_clear()
    assert get_settings().db_path == dev_db  # the rest of the suite is back on its own database
