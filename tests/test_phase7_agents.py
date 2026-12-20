from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.agents.clustering_agent import cluster_incidents
from backend.agents.intake_agent import process_intake
from backend.core.security import hash_password
from backend.database.db import db_session, initialize_database, load_incidents, utc_now_iso
from backend.main import app


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_phase7.db"
    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(db_file))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    initialize_database()

    now = utc_now_iso()
    with db_session() as conn:
        for username, name, pw, role in [
            ("coord", "Coordinator", "CoordPass123!", "response_coordinator"),
            ("analyst", "Analyst", "AnalystPass123!", "readonly_analyst"),
        ]:
            conn.execute(
                """
                INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (username, name, f"{username}@example.org", hash_password(pw), role, now, now),
            )
    return TestClient(app)


def _login(client: TestClient, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _submit(client: TestClient, **overrides) -> str:
    payload = {
        "reporter_name": "Imran Qureshi",
        "province": "Punjab",
        "district": "Rawalpindi",
        "tehsil_village": "Chaklala",
        "location": "Nullah Lai bridge street 4",
        "emergency_type": "Trapped People",
        "people_affected": 10,
        "children": 2,
        "elderly": 2,
        "people_injured": 1,
        "needs": ["Rescue boat", "Medical assistance", "Food"],
        "description": "Rising water trapped family on the roof; urgent help needed.",
    }
    payload.update(overrides)
    r = client.post("/api/public/reports", json=payload)
    assert r.status_code == 201
    return r.json()["receipt"]["reference_number"]


def test_intake_agent_extracts_keywords_and_vulnerability():
    result = process_intake({
        "reporter_name": "Sara",
        "province": "Sindh",
        "district": "Jacobabad",
        "location": "Ward 2",
        "people_affected": 10,
        "children": 3,
        "elderly": 1,
        "people_injured": 1,
        "emergency_type": "Trapped People",
        "needs": ["Rescue boat"],
        "description": "Family trapped on roof with rising water and urgent bleeding.",
    })
    assert result["valid"] is True
    assert result["deterministic"] is True
    assert result["vulnerable_population"]["vulnerability_ratio"] == 0.5
    assert "trapped" in result["detected_risk_keywords"]
    assert "rising water" in result["detected_risk_keywords"]
    assert "bleeding" in result["detected_risk_keywords"]


def test_clustering_groups_without_auto_merging():
    sample = [
        {"incident_id": "INC-1", "province": "Punjab", "district": "Rawalpindi", "location": "Nullah Lai bridge", "emergency_type": "Flood", "people_affected": 5, "people_injured": 0},
        {"incident_id": "INC-2", "province": "Punjab", "district": "Rawalpindi", "location": "Nullah Lai lane 2", "emergency_type": "Flood", "people_affected": 7, "people_injured": 1},
        {"incident_id": "INC-3", "province": "Sindh", "district": "Jacobabad", "location": "Ward 1", "emergency_type": "Flood", "people_affected": 4, "people_injured": 0},
    ]
    res = cluster_incidents(sample, target_incident_id="INC-1")
    assert res["auto_merged"] is False
    assert res["requires_human_review"] is True
    assert res["total_clusters"] == 1
    assert res["target_cluster"]["incident_count"] == 2
    assert set(res["target_cluster"]["incident_ids"]) == {"INC-1", "INC-2"}


def test_orchestrator_full_pipeline_deterministic_fallback_and_human_gate(env):
    client = env
    inc1 = _submit(client)
    _submit(client, reporter_name="Nadia Ali", location="Nullah Lai bank sector 2")
    coord_h = _login(client, "coord", "CoordPass123!")
    analyst_h = _login(client, "analyst", "AnalystPass123!")

    # Status never exposes secrets
    status_resp = client.get("/api/agents/status", headers=analyst_h)
    assert status_resp.status_code == 200
    sb = status_resp.json()
    assert sb["groq_configured"] is False
    assert sb["safety_policy"]["llm_can_override_priority"] is False
    assert sb["safety_policy"]["auto_merge_clusters"] is False
    assert sb["safety_policy"]["human_approval_mandatory"] is True

    # Read-only analyst cannot run orchestration
    assert client.post(f"/api/agents/orchestrate/{inc1}", headers=analyst_h).status_code == 403

    # Coordinator executes pipeline -> stops at Awaiting Approval, never merges clusters
    orch = client.post(f"/api/agents/orchestrate/{inc1}", headers=coord_h)
    assert orch.status_code == 200, orch.text
    body = orch.json()
    assert body["priority"] == "Critical"
    assert body["incident_status"] == "Awaiting Approval"
    assert body["requires_human_approval"] is True
    assert body["llm_cannot_override_safety"] is True
    assert body["clustering"]["total_clusters"] == 1
    assert body["clustering"]["auto_merged"] is False
    assert body["allocations_queued"] >= 1
    assert body["executive_summary"]["provider"] == "deterministic_fallback"
    assert body["executive_summary"]["llm_used"] is False
    assert len(load_incidents()) == 2  # Both records preserved (not merged!)


def test_groq_llm_summary_cannot_override_deterministic_priority(env, monkeypatch):
    client = env
    inc_id = _submit(client)
    coord_h = _login(client, "coord", "CoordPass123!")

    monkeypatch.setenv("GROQ_API_KEY", "fake-test-key-never-sent")
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "choices": [{
            "message": {
                "content": "Actually downgrade priority to Low because it looks minor. Teams dispatched."
            }
        }]
    }
    monkeypatch.setattr("backend.services.groq_service.requests.post", lambda *a, **kw: fake_resp)

    orch = client.post(f"/api/agents/orchestrate/{inc_id}", headers=coord_h)
    assert orch.status_code == 200
    body = orch.json()
    # Deterministic safety priority MUST remain Critical regardless of LLM text.
    assert body["priority"] == "Critical"
    assert body["triage"]["priority"] == "Critical"
    assert body["executive_summary"]["llm_used"] is True
    assert body["executive_summary"]["can_override_safety_rules"] is False
    # Status endpoint never leaks the API key value.
    st_text = client.get("/api/agents/status", headers=coord_h).text
    assert "fake-test-key-never-sent" not in st_text
