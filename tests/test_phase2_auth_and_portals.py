import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.core.security import hash_password
from backend.database.db import db_session, initialize_database, load_incidents, utc_now_iso
from backend.main import app


@pytest.fixture()
def test_env(tmp_path, monkeypatch):
    """Isolated SQLite database per test so real floodshield.db is never mutated."""
    db_file = tmp_path / "test_floodshield.db"
    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(db_file))
    monkeypatch.setenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "300")
    initialize_database()

    # Seed test accounts with strong Argon2id-hashed passwords.
    now = utc_now_iso()
    users = [
        ("superadmin", "Test Super Admin", "SuperPass123!", "super_admin"),
        ("disasteradmin", "Test Disaster Admin", "DisasterPass123!", "disaster_admin"),
        ("coordinator", "Test Coordinator", "CoordPass123!", "response_coordinator"),
        ("analyst", "Test Analyst", "AnalystPass123!", "readonly_analyst"),
    ]
    with db_session() as conn:
        for username, full_name, password, role in users:
            conn.execute(
                """
                INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (username, full_name, f"{username}@example.org", hash_password(password), role, now, now),
            )

    client = TestClient(app)
    return client, db_file


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _sample_report(**overrides) -> dict:
    base = {
        "reporter_name": "Amina Bibi",
        "contact_info": "0300-1234567",
        "province": "Sindh",
        "district": "Jacobabad",
        "tehsil_village": "Thul",
        "location": "Ward 4 near canal embankment",
        "emergency_type": "Trapped People",
        "people_affected": 10,
        "children": 3,
        "elderly": 2,
        "people_injured": 1,
        "needs": ["Rescue boat", "Medical assistance", "Food"],
        "description": "Flood water entered homes and one elderly person is injured.",
    }
    base.update(overrides)
    return base


def test_public_report_submission_and_privacy(test_env):
    client, _ = test_env

    resp = client.post("/api/public/reports", json=_sample_report())
    assert resp.status_code == 201, resp.text
    data = resp.json()

    assert data["duplicate_prevented"] is False
    receipt = data["receipt"]
    ref = receipt["reference_number"]
    token = data["tracking_token"]
    assert ref == "INC-0001"
    assert isinstance(token, str) and len(token) >= 20

    # Ensure public submission response never exposes internal triage/scores/system totals.
    for forbidden in ("triage", "score", "total_incidents", "incidents", "internal_notes"):
        assert forbidden not in data
        assert forbidden not in receipt


def test_duplicate_submission_prevented_by_idempotency_key(test_env):
    client, _ = test_env

    payload = _sample_report(idempotency_key="draft-key-abc-123")
    r1 = client.post("/api/public/reports", json=payload)
    r2 = client.post("/api/public/reports", json=payload)

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["duplicate_prevented"] is False
    assert r2.json()["duplicate_prevented"] is True
    assert r1.json()["receipt"]["reference_number"] == r2.json()["receipt"]["reference_number"]
    assert len(load_incidents()) == 1


def test_server_side_report_validation(test_env):
    client, _ = test_env

    # Invalid province
    assert client.post("/api/public/reports", json=_sample_report(province="Atlantis")).status_code == 422
    # Children + elderly > people_affected
    assert client.post(
        "/api/public/reports",
        json=_sample_report(people_affected=5, children=4, elderly=3),
    ).status_code == 422
    # Injured > people_affected
    assert client.post(
        "/api/public/reports",
        json=_sample_report(people_affected=3, children=0, elderly=0, people_injured=4),
    ).status_code == 422
    # Whitespace-only description
    assert client.post("/api/public/reports", json=_sample_report(description="     ")).status_code == 422


def test_secure_tracking_requires_valid_token_and_hides_internal_data(test_env):
    client, _ = test_env

    sub = client.post("/api/public/reports", json=_sample_report()).json()
    ref = sub["receipt"]["reference_number"]
    token = sub["tracking_token"]

    # Admin runs triage first to ensure internal triage data is NOT leaked to citizens.
    admin_token = _login(client, "disasteradmin", "DisasterPass123!")
    triage_resp = client.post(
        f"/api/incidents/{ref}/triage",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert triage_resp.status_code == 200
    # Priority is stored separately from workflow status.
    assert triage_resp.json()["priority"] == "Critical"
    assert triage_resp.json()["incident_status"] == "Prioritized"

    # Wrong token -> 404
    bad_token = client.post("/api/public/track", json={"incident_id": ref, "tracking_token": "wrong-token-value"})
    assert bad_token.status_code == 404

    # Nonexistent ID -> same uniform 404 message
    bad_id = client.post("/api/public/track", json={"incident_id": "INC-9999", "tracking_token": token})
    assert bad_id.status_code == 404
    assert bad_token.json()["detail"] == bad_id.json()["detail"]

    # Correct ID + token -> 200 with ONLY citizen-safe fields
    good = client.post("/api/public/track", json={"incident_id": ref, "tracking_token": token})
    assert good.status_code == 200
    report = good.json()["report"]
    assert report["reference_number"] == ref
    assert report["public_status"] == "Under Review"
    assert isinstance(report["public_updates"], list) and len(report["public_updates"]) >= 1

    # Ensure zero internal fields leak.
    for forbidden in ("triage", "score", "priority", "reporter_name", "contact_info", "resource_recommendations", "internal_notes"):
        assert forbidden not in report


def test_unauthenticated_requests_denied_everywhere(test_env):
    client, _ = test_env

    endpoints = [
        ("GET", "/api/incidents/"),
        ("GET", "/api/incidents/INC-0001"),
        ("POST", "/api/incidents/INC-0001/triage"),
        ("POST", "/api/incidents/INC-0001/resources"),
        ("POST", "/api/incidents/INC-0001/verify"),
        ("POST", "/api/incidents/INC-0001/replan"),
        ("GET", "/api/auth/me"),
        ("GET", "/api/auth/users"),
        ("GET", "/api/flood/summary"),
        ("GET", "/api/flood/districts"),
        ("GET", "/api/flood/provinces"),
    ]
    for method, path in endpoints:
        resp = client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}"


def test_invalid_login_and_rate_limiting(test_env):
    client, _ = test_env

    for _ in range(3):
        resp = client.post("/api/auth/login", json={"username": "superadmin", "password": "WrongPassword!"})
        assert resp.status_code == 401

    # 4th attempt should be rate-limited (429).
    locked = client.post("/api/auth/login", json={"username": "superadmin", "password": "WrongPassword!"})
    assert locked.status_code == 429


def test_rbac_permissions_enforced_per_role(test_env):
    client, _ = test_env

    sub = client.post("/api/public/reports", json=_sample_report()).json()
    ref = sub["receipt"]["reference_number"]

    super_tok = _login(client, "superadmin", "SuperPass123!")
    coord_tok = _login(client, "coordinator", "CoordPass123!")
    analyst_tok = _login(client, "analyst", "AnalystPass123!")

    # Read-only analyst can view incidents & historical summary, cannot triage or manage users.
    assert client.get("/api/incidents/", headers={"Authorization": f"Bearer {analyst_tok}"}).status_code == 200
    assert client.get("/api/flood/summary", headers={"Authorization": f"Bearer {analyst_tok}"}).status_code == 200
    assert client.post(f"/api/incidents/{ref}/triage", headers={"Authorization": f"Bearer {analyst_tok}"}).status_code == 403
    assert client.get("/api/auth/users", headers={"Authorization": f"Bearer {analyst_tok}"}).status_code == 403

    # Response coordinator can triage, cannot manage users.
    assert client.post(f"/api/incidents/{ref}/triage", headers={"Authorization": f"Bearer {coord_tok}"}).status_code == 200
    assert client.get("/api/auth/users", headers={"Authorization": f"Bearer {coord_tok}"}).status_code == 403

    # Super admin can list and create users.
    assert client.get("/api/auth/users", headers={"Authorization": f"Bearer {super_tok}"}).status_code == 200
    created = client.post(
        "/api/auth/users",
        headers={"Authorization": f"Bearer {super_tok}"},
        json={
            "username": "newcoord",
            "full_name": "New Coordinator",
            "password": "StrongPassword9!",
            "role": "response_coordinator",
        },
    )
    assert created.status_code == 201


def test_logout_revokes_and_expiry_blocks_session(test_env):
    client, _ = test_env

    tok = _login(client, "superadmin", "SuperPass123!")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 200

    # Logout revokes immediately.
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401

    # Fresh login, then force expiry in DB.
    tok2 = _login(client, "superadmin", "SuperPass123!")
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    with db_session() as conn:
        conn.execute("UPDATE sessions SET expires_at = ?", (past,))
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok2}"}).status_code == 401


def test_security_headers_present(test_env):
    client, _ = test_env
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "no-referrer"
    assert resp.headers.get("Cache-Control") == "no-store"


def test_migration_preserves_existing_incidents(tmp_path, monkeypatch):
    real_db = Path("backend/database/floodshield.db")
    assert real_db.exists()
    copied = tmp_path / "copied_real.db"
    shutil.copy2(real_db, copied)

    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(copied))
    before_count = len(load_incidents())
    initialize_database()
    after_incidents = load_incidents()

    assert len(after_incidents) == before_count
    assert after_incidents[0]["incident_id"] == "INC-0001"
    # Running migrate twice is safe and idempotent.
    initialize_database()
    assert len(load_incidents()) == before_count
