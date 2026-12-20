import importlib
import pathlib
import re

import pytest
from fastapi.testclient import TestClient

from backend.core.security import hash_password
from backend.database.db import db_session, initialize_database, load_incidents, utc_now_iso
import backend.main as main_module

PUBLIC_ALLOWLIST = {
    ("GET", "/"),
    ("GET", "/health"),
    ("POST", "/api/public/reports"),
    ("POST", "/api/public/track"),
    ("POST", "/api/auth/login"),
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_phase9.db"
    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(db_file))
    initialize_database()
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'super_admin', 1, ?, ?)
            """,
            ("rootadmin", "Root Admin", "root@example.org", hash_password("StrongRootPass1!"), now, now),
        )
    return TestClient(main_module.app), db_file


def test_every_non_public_route_rejects_unauthenticated_requests(client):
    test_client, _ = client
    schema = main_module.app.openapi()
    checked = 0

    for path, ops in schema["paths"].items():
        concrete_path = (
            path.replace("{incident_id}", "INC-0001")
                .replace("{resource_id}", "1")
                .replace("{allocation_id}", "1")
                .replace("{user_id}", "1")
        )
        for method in ops:
            upper = method.upper()
            if (upper, path) in PUBLIC_ALLOWLIST:
                continue
            resp = test_client.request(upper, concrete_path)
            assert resp.status_code == 401, f"Unprotected endpoint: {upper} {path} -> {resp.status_code}"
            checked += 1

    assert checked >= 25


def test_database_records_survive_module_reinitialization(client):
    test_client, db_file = client
    sub = test_client.post(
        "/api/public/reports",
        json={
            "reporter_name": "Persistence Test Citizen",
            "province": "Sindh",
            "district": "Jacobabad",
            "location": "Main Embankment Road",
            "emergency_type": "Flood",
            "people_affected": 6,
            "children": 2,
            "elderly": 1,
            "people_injured": 0,
            "needs": ["Food", "Drinking water"],
            "description": "Testing persistence across simulated backend restart.",
        },
    )
    assert sub.status_code == 201
    ref = sub.json()["receipt"]["reference_number"]
    token = sub.json()["tracking_token"]

    # Simulate backend restart by re-initializing DB and reloading main module.
    importlib.reload(main_module)
    initialize_database()

    assert db_file.exists()
    persisted = load_incidents()
    assert any(i["incident_id"] == ref for i in persisted)

    # Citizen tracking still works after restart.
    restarted_client = TestClient(main_module.app)
    tracked = restarted_client.post("/api/public/track", json={"incident_id": ref, "tracking_token": token})
    assert tracked.status_code == 200
    assert tracked.json()["report"]["reference_number"] == ref


def test_no_hardcoded_api_keys_in_source():
    patterns = [
        re.compile(r"gsk_[A-Za-z0-9]{20,}"),
        re.compile(r"sk-[A-Za-z0-9]{20,}"),
    ]
    skip_dirs = {".venv", "__pycache__", ".pytest_cache", "raw", ".git"}
    hits = []
    for path in pathlib.Path(".").rglob("*.py"):
        if any(part in skip_dirs for part in path.parts):
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for pat in patterns:
            if pat.search(content):
                hits.append(str(path))
    assert hits == [], f"Potential hardcoded API keys found in: {hits}"
