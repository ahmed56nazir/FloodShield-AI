import pytest
from fastapi.testclient import TestClient

from backend.core.security import hash_password
from backend.database.db import db_session, initialize_database, utc_now_iso
from backend.main import app


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_phase5.db"
    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(db_file))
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


def _submit_report(client: TestClient) -> str:
    r = client.post(
        "/api/public/reports",
        json={
            "reporter_name": "Tariq Mahmood",
            "province": "Punjab",
            "district": "Rawalpindi",
            "location": "Sector G-4 near stream",
            "emergency_type": "Flood",
            "people_affected": 8,
            "children": 2,
            "elderly": 1,
            "people_injured": 0,
            "needs": ["Food", "Drinking water"],
            "description": "Rising flood water entered ground floor rooms.",
        },
    )
    assert r.status_code == 201
    return r.json()["receipt"]["reference_number"]


def test_verification_statuses_history_and_replanning_next_steps(env):
    client = env
    inc_id = _submit_report(client)
    coord_h = _login(client, "coord", "CoordPass123!")

    # Replanning before verification -> 400
    assert client.post(f"/api/incidents/{inc_id}/replan", headers=coord_h).status_code == 400

    # 1/4 checks -> Pending
    v1 = client.post(
        f"/api/incidents/{inc_id}/verify",
        headers=coord_h,
        json={
            "team_arrived": True,
            "medical_support_delivered": False,
            "food_delivered": False,
            "people_accounted_for": False,
            "outstanding_requirements": "Clean drinking water needed for 8 people.",
            "notes": "Initial simulated check.",
            "is_simulated": True,
        },
    )
    assert v1.status_code == 200
    b1 = v1.json()
    assert b1["incident_status"] == "Pending"
    assert b1["verification"]["progress_percent"] == 25
    assert b1["verification"]["is_simulated"] is True
    assert len(b1["verification"]["completed_tasks"]) == 1
    assert len(b1["verification"]["pending_tasks"]) == 3

    # Replanning identifies pending tasks + outstanding requirements + human approval
    rp1 = client.post(f"/api/incidents/{inc_id}/replan", headers=coord_h)
    assert rp1.status_code == 200
    replan = rp1.json()["replanning"]
    assert replan["replanning_required"] is True
    assert replan["requires_human_approval"] is True
    assert any("Clean drinking water" in s["recommended_action"] for s in replan["recommended_next_steps"])
    assert len(replan["pending_tasks"]) == 4  # 3 checks + 1 outstanding req

    # 2/4 checks -> Partially Completed
    v2 = client.post(
        f"/api/incidents/{inc_id}/verify",
        headers=coord_h,
        json={
            "team_arrived": True,
            "medical_support_delivered": True,
            "food_delivered": False,
            "people_accounted_for": False,
            "is_simulated": True,
        },
    )
    assert v2.status_code == 200
    assert v2.json()["incident_status"] == "Partially Completed"

    # 4/4 checks -> Resolved, no pending tasks
    v3 = client.post(
        f"/api/incidents/{inc_id}/verify",
        headers=coord_h,
        json={
            "team_arrived": True,
            "medical_support_delivered": True,
            "food_delivered": True,
            "people_accounted_for": True,
            "is_simulated": True,
        },
    )
    assert v3.status_code == 200
    assert v3.json()["incident_status"] == "Resolved"
    assert v3.json()["verification"]["requires_replanning"] is False

    rp_done = client.post(f"/api/incidents/{inc_id}/replan", headers=coord_h).json()["replanning"]
    assert rp_done["replanning_required"] is False
    assert len(rp_done["recommended_next_steps"]) == 0

    # Verification history preserves all 3 submissions
    hist = client.get(f"/api/incidents/{inc_id}/verifications", headers=coord_h)
    assert hist.status_code == 200
    assert len(hist.json()["records"]) == 3
    assert hist.json()["records"][0]["verification_status"] == "Resolved"


def test_verification_rbac_enforced(env):
    client = env
    inc_id = _submit_report(client)
    analyst_h = _login(client, "analyst", "AnalystPass123!")

    assert client.post(
        f"/api/incidents/{inc_id}/verify",
        headers=analyst_h,
        json={"team_arrived": True},
    ).status_code == 403
    assert client.post(f"/api/incidents/{inc_id}/replan", headers=analyst_h).status_code == 403
    assert client.get(f"/api/incidents/{inc_id}/verifications", headers=analyst_h).status_code == 200
