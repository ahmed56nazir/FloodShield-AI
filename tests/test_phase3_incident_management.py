import pytest
from fastapi.testclient import TestClient

from backend.core.security import hash_password
from backend.database.db import db_session, initialize_database, utc_now_iso
from backend.main import app


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_phase3.db"
    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(db_file))
    initialize_database()

    now = utc_now_iso()
    with db_session() as conn:
        for username, name, pw, role in [
            ("admin", "Admin User", "AdminPass123!", "disaster_admin"),
            ("coord", "Coordinator User", "CoordPass123!", "response_coordinator"),
            ("analyst", "Analyst User", "AnalystPass123!", "readonly_analyst"),
        ]:
            conn.execute(
                """
                INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (username, name, f"{username}@example.org", hash_password(pw), role, now, now),
            )

    client = TestClient(app)
    return client


def _login(client: TestClient, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _submit_report(client: TestClient, **overrides) -> tuple[str, str]:
    payload = {
        "reporter_name": "Bilal Ahmed",
        "contact_info": "0311-5550199",
        "province": "Sindh",
        "district": "Jacobabad",
        "tehsil_village": "Thul",
        "location": "North Canal Road",
        "emergency_type": "Trapped People",
        "people_affected": 12,
        "children": 3,
        "elderly": 2,
        "people_injured": 1,
        "needs": ["Rescue boat", "Medical assistance", "Food"],
        "description": "Families stranded near rising canal water.",
    }
    payload.update(overrides)
    r = client.post("/api/public/reports", json=payload)
    assert r.status_code == 201, r.text
    body = r.json()
    return body["receipt"]["reference_number"], body["tracking_token"]


def test_search_and_multi_field_filtering(env):
    client = env
    inc1, _ = _submit_report(client, province="Sindh", district="Jacobabad", emergency_type="Trapped People")
    inc2, _ = _submit_report(
        client,
        reporter_name="Sadia Khan",
        province="Punjab",
        district="Rawalpindi",
        location="Nullah Lai sector 4",
        emergency_type="Flood",
        people_injured=0,
        children=0,
        elderly=0,
        people_affected=4,
        description="Street flooding reported near bridge.",
    )
    headers = _login(client, "admin", "AdminPass123!")

    # Triage inc1 -> Critical, leave inc2 Unassessed
    client.post(f"/api/incidents/{inc1}/triage", headers=headers)

    by_prov = client.get("/api/incidents/", params={"province": "Punjab"}, headers=headers).json()
    assert by_prov["total_incidents"] == 2
    assert by_prov["filtered_count"] == 1
    assert by_prov["incidents"][0]["incident_id"] == inc2

    by_prio = client.get("/api/incidents/", params={"priority": "Critical"}, headers=headers).json()
    assert by_prio["filtered_count"] == 1
    assert by_prio["incidents"][0]["incident_id"] == inc1

    by_unassessed = client.get("/api/incidents/", params={"priority": "Unassessed"}, headers=headers).json()
    assert by_unassessed["filtered_count"] == 1
    assert by_unassessed["incidents"][0]["incident_id"] == inc2

    by_type = client.get("/api/incidents/", params={"emergency_type": "Flood"}, headers=headers).json()
    assert by_type["filtered_count"] == 1

    by_search = client.get("/api/incidents/", params={"search": "Nullah Lai"}, headers=headers).json()
    assert by_search["filtered_count"] == 1
    assert by_search["incidents"][0]["incident_id"] == inc2


def test_resolved_status_blocked_without_verification_and_allowed_after(env):
    client = env
    inc_id, _ = _submit_report(client)
    headers = _login(client, "admin", "AdminPass123!")

    # Valid intermediate transition
    ok_resp = client.patch(
        f"/api/incidents/{inc_id}/status",
        json={"status": "Under Assessment", "reason": "Coordinator opened review."},
        headers=headers,
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "Under Assessment"

    # Attempt to jump to Resolved without verification -> 400
    blocked = client.patch(
        f"/api/incidents/{inc_id}/status",
        json={"status": "Resolved"},
        headers=headers,
    )
    assert blocked.status_code == 400

    # Partial verification (2/4) -> still blocked
    client.post(
        f"/api/incidents/{inc_id}/verify",
        json={"team_arrived": True, "medical_support_delivered": True, "food_delivered": False, "people_accounted_for": False},
        headers=headers,
    )
    still_blocked = client.patch(
        f"/api/incidents/{inc_id}/status",
        json={"status": "Resolved"},
        headers=headers,
    )
    assert still_blocked.status_code == 400

    # Complete verification (4/4) -> Resolved allowed
    client.post(
        f"/api/incidents/{inc_id}/verify",
        json={"team_arrived": True, "medical_support_delivered": True, "food_delivered": True, "people_accounted_for": True},
        headers=headers,
    )
    resolved = client.patch(
        f"/api/incidents/{inc_id}/status",
        json={"status": "Resolved", "reason": "All checks verified."},
        headers=headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "Resolved"


def test_internal_notes_private_and_public_updates_visible_to_citizen(env):
    client = env
    inc_id, token = _submit_report(client)
    coord_headers = _login(client, "coord", "CoordPass123!")

    secret_note = "CONFIDENTIAL: Helicopter staging delayed pending weather check."
    public_msg = "Your report has been reviewed by an authorized coordinator (demo)."

    n_resp = client.post(
        f"/api/incidents/{inc_id}/notes",
        json={"note": secret_note},
        headers=coord_headers,
    )
    assert n_resp.status_code == 201

    p_resp = client.post(
        f"/api/incidents/{inc_id}/public-updates",
        json={"message": public_msg},
        headers=coord_headers,
    )
    assert p_resp.status_code == 201

    # Citizen tracking sees public update ONLY — NEVER the internal note.
    track_resp = client.post("/api/public/track", json={"incident_id": inc_id, "tracking_token": token})
    assert track_resp.status_code == 200
    track_text = track_resp.text
    assert public_msg in track_text
    assert secret_note not in track_text
    assert "CONFIDENTIAL" not in track_text

    # Admin detail view sees BOTH and full attributed history.
    detail = client.get(f"/api/incidents/{inc_id}", headers=coord_headers).json()
    assert any(n["note"] == secret_note for n in detail["internal_notes"])
    assert any(u["message"] == public_msg for u in detail["public_updates"])
    actions = {h["action"] for h in detail["history"]}
    assert {"incident_created", "internal_note_added", "public_update_published"}.issubset(actions)
    assert all(h["actor_username"] and h["created_at"] for h in detail["history"])


def test_phase3_rbac_and_audit_log_access(env):
    client = env
    inc_id, _ = _submit_report(client)
    analyst_headers = _login(client, "analyst", "AnalystPass123!")
    admin_headers = _login(client, "admin", "AdminPass123!")
    coord_headers = _login(client, "coord", "CoordPass123!")

    # Read-only analyst can read incident detail & history, cannot mutate or view audit logs.
    assert client.get(f"/api/incidents/{inc_id}", headers=analyst_headers).status_code == 200
    assert client.get(f"/api/incidents/{inc_id}/history", headers=analyst_headers).status_code == 200
    assert client.patch(f"/api/incidents/{inc_id}/status", json={"status": "Under Assessment"}, headers=analyst_headers).status_code == 403
    assert client.post(f"/api/incidents/{inc_id}/notes", json={"note": "blocked"}, headers=analyst_headers).status_code == 403
    assert client.post(f"/api/incidents/{inc_id}/public-updates", json={"message": "blocked"}, headers=analyst_headers).status_code == 403
    assert client.get("/api/incidents/audit-logs", headers=analyst_headers).status_code == 403

    # Coordinator cannot view audit logs; Disaster Admin can.
    assert client.get("/api/incidents/audit-logs", headers=coord_headers).status_code == 403
    logs_resp = client.get("/api/incidents/audit-logs", headers=admin_headers)
    assert logs_resp.status_code == 200
    assert len(logs_resp.json()["logs"]) >= 1
