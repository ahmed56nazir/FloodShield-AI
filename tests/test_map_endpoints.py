import pytest
from fastapi.testclient import TestClient

from backend.core.security import hash_password
from backend.database.db import db_session, initialize_database, utc_now_iso
from backend.main import app


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_map.db"
    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(db_file))
    initialize_database()
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'disaster_admin', 1, ?, ?)
            """,
            ("mapadmin", "Map Admin", "map@example.org", hash_password("MapAdminPass1!"), now, now),
        )
    return TestClient(app)


def _login(client: TestClient) -> dict:
    r = client.post("/api/auth/login", json={"username": "mapadmin", "password": "MapAdminPass1!"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _submit(client: TestClient, district: str, province: str, injured: int = 0) -> str:
    r = client.post(
        "/api/public/reports",
        json={
            "reporter_name": "Map Tester",
            "province": province,
            "district": district,
            "location": "Main road near river",
            "emergency_type": "Flood",
            "people_affected": 8,
            "people_injured": injured,
            "needs": ["Rescue boat"],
            "description": "Testing real Pakistan centroid map placement.",
        },
    )
    assert r.status_code == 201
    return r.json()["receipt"]["reference_number"]


def test_map_endpoint_requires_auth(env):
    assert env.get("/api/incidents/map").status_code == 401


def test_map_returns_real_pakistan_centroids_and_separates_stacked_pins(env):
    client = env
    headers = _login(client)

    inc1 = _submit(client, "Rawalpindi", "Punjab", injured=2)
    _submit(client, "Rawalpindi", "Punjab", injured=0)
    _submit(client, "Jacobabad", "Sindh", injured=1)

    # Triage first Rawalpindi report -> High priority
    client.post(f"/api/incidents/{inc1}/triage", headers=headers)

    resp = client.get("/api/incidents/map", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_mapped"] == 3
    assert body["unmatched_districts"] == 0

    points = body["points"]
    for p in points:
        assert 23.0 <= p["lat"] <= 38.0
        assert 60.0 <= p["lon"] <= 78.0
        assert "EPSG:4326" in p["coord_precision"]

    rwp = [p for p in points if p["district"] == "Rawalpindi"]
    assert len(rwp) == 2
    assert (rwp[0]["lat"], rwp[0]["lon"]) != (rwp[1]["lat"], rwp[1]["lon"])
    assert any(p["marker_offset"] for p in rwp)

    # Province filter works
    sindh_only = client.get("/api/incidents/map", params={"province": "Sindh"}, headers=headers).json()
    assert sindh_only["total_mapped"] == 1
    assert sindh_only["points"][0]["district"] == "Jacobabad"
