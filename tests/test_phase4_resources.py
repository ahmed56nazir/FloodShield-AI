import pytest
from fastapi.testclient import TestClient

from backend.core.security import hash_password
from backend.database.db import db_session, initialize_database, utc_now_iso
from backend.main import app


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_phase4.db"
    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(db_file))
    initialize_database()

    now = utc_now_iso()
    with db_session() as conn:
        for username, name, pw, role in [
            ("dadmin", "Disaster Admin", "AdminPass123!", "disaster_admin"),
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


def _submit_and_triage(client: TestClient, headers: dict, **overrides) -> str:
    payload = {
        "reporter_name": "Zainab Noor",
        "province": "Sindh",
        "district": "Jacobabad",
        "location": "Village Shahpur",
        "emergency_type": "Trapped People",
        "people_affected": 20,
        "children": 4,
        "elderly": 2,
        "people_injured": 3,
        "needs": ["Rescue boat", "Medical assistance", "Food", "Drinking water", "Shelter", "Ambulance", "Rescue team"],
        "description": "Severe floodwaters trapped twenty villagers needing urgent rescue.",
    }
    payload.update(overrides)
    sub = client.post("/api/public/reports", json=payload)
    assert sub.status_code == 201, sub.text
    inc_id = sub.json()["receipt"]["reference_number"]
    tri = client.post(f"/api/incidents/{inc_id}/triage", headers=headers)
    assert tri.status_code == 200
    return inc_id


def test_seeded_simulated_inventory_covers_all_8_categories(env):
    client = env
    headers = _login(client, "analyst", "AnalystPass123!")

    r = client.get("/api/resources/", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["simulated_count"] == body["total_items"]
    assert body["verified_count"] == 0
    categories = {item["category"] for item in body["resources"]}
    assert categories == {
        "Rescue Boats",
        "Rescue Teams",
        "Ambulances",
        "Medical Teams",
        "Food Supplies",
        "Drinking Water",
        "Temporary Shelters",
        "Emergency Equipment",
    }


def test_inventory_crud_and_validation(env):
    client = env
    admin_h = _login(client, "dadmin", "AdminPass123!")

    # Reject available > total
    bad = client.post(
        "/api/resources/",
        headers=admin_h,
        json={
            "category": "Emergency Equipment",
            "name": "Life Jacket Bundle",
            "province": "Punjab",
            "district": "Multan",
            "total_quantity": 5,
            "available_quantity": 10,
            "unit": "bundles",
            "inventory_source": "Verified",
        },
    )
    assert bad.status_code == 422

    created = client.post(
        "/api/resources/",
        headers=admin_h,
        json={
            "category": "Emergency Equipment",
            "name": "Life Jacket Bundle",
            "province": "Punjab",
            "district": "Multan",
            "total_quantity": 15,
            "available_quantity": 12,
            "unit": "bundles",
            "inventory_source": "Verified",
        },
    )
    assert created.status_code == 201
    res_id = created.json()["resource"]["resource_id"]
    assert created.json()["resource"]["inventory_source"] == "Verified"

    upd = client.patch(
        f"/api/resources/{res_id}",
        headers=admin_h,
        json={"available_quantity": 15, "availability_status": "Available"},
    )
    assert upd.status_code == 200
    assert upd.json()["resource"]["available_quantity"] == 15


def test_recommendation_requires_human_approval_and_deducts_inventory_atomically(env):
    client = env
    admin_h = _login(client, "dadmin", "AdminPass123!")
    coord_h = _login(client, "coord", "CoordPass123!")

    inc_id = _submit_and_triage(client, coord_h)

    # Coordinator generates recommendations -> Pending Approval ONLY
    rec = client.post(f"/api/resources/recommend/{inc_id}", headers=coord_h)
    assert rec.status_code == 200, rec.text
    allocs = rec.json()["allocations"]
    assert len(allocs) >= 6
    assert all(a["approval_status"] == "Pending Approval" for a in allocs)
    assert all(a["allocated_quantity"] == 0 for a in allocs)

    # Coordinator CANNOT approve (mandatory human approval role gate)
    boat_alloc = next(a for a in allocs if a["category"] == "Rescue Boats")
    denied = client.post(
        f"/api/resources/allocations/{boat_alloc['allocation_id']}/review",
        headers=coord_h,
        json={"decision": "Approve"},
    )
    assert denied.status_code == 403

    # Check stock before approval
    inv_before = client.get("/api/resources/", params={"district": "Jacobabad", "category": "Rescue Boats"}, headers=admin_h).json()["resources"][0]
    avail_before = inv_before["available_quantity"]

    # Milestone update blocked before approval
    ms_blocked = client.patch(
        f"/api/resources/allocations/{boat_alloc['allocation_id']}/milestone",
        headers=admin_h,
        json={"milestone_status": "En Route (Simulated)"},
    )
    assert ms_blocked.status_code == 400

    # Disaster Admin approves -> deducts stock atomically & allows simulated milestones
    appr = client.post(
        f"/api/resources/allocations/{boat_alloc['allocation_id']}/review",
        headers=admin_h,
        json={"decision": "Approve", "review_notes": "Approved for demo drill."},
    )
    assert appr.status_code == 200
    assert appr.json()["allocation"]["approval_status"] == "Approved"
    assert appr.json()["allocation"]["milestone_status"] == "Allocation Logged (Simulated)"

    inv_after = client.get("/api/resources/", params={"district": "Jacobabad", "category": "Rescue Boats"}, headers=admin_h).json()["resources"][0]
    assert inv_after["available_quantity"] == avail_before - boat_alloc["recommended_quantity"]

    # Milestone update now succeeds
    ms_ok = client.patch(
        f"/api/resources/allocations/{boat_alloc['allocation_id']}/milestone",
        headers=admin_h,
        json={"milestone_status": "En Route (Simulated)"},
    )
    assert ms_ok.status_code == 200

    # Rejecting another recommendation leaves inventory untouched
    food_alloc = next(a for a in allocs if a["category"] == "Food Supplies")
    food_before = client.get("/api/resources/", params={"district": "Jacobabad", "category": "Food Supplies"}, headers=admin_h).json()["resources"][0]["available_quantity"]
    rej = client.post(
        f"/api/resources/allocations/{food_alloc['allocation_id']}/review",
        headers=admin_h,
        json={"decision": "Reject", "review_notes": "Handled by alternate supply."},
    )
    assert rej.status_code == 200
    assert rej.json()["allocation"]["approval_status"] == "Rejected"
    food_after = client.get("/api/resources/", params={"district": "Jacobabad", "category": "Food Supplies"}, headers=admin_h).json()["resources"][0]["available_quantity"]
    assert food_after == food_before


def test_shortage_detected_for_unstocked_district(env):
    client = env
    admin_h = _login(client, "dadmin", "AdminPass123!")

    inc_id = _submit_and_triage(client, admin_h, province="Gilgit Baltistan", district="Skardu")
    rec = client.post(f"/api/resources/recommend/{inc_id}", headers=admin_h)
    assert rec.status_code == 200
    summary = rec.json()["summary"]
    assert summary["shortage_count"] >= 1
    assert all(a["shortage_quantity"] > 0 and a["recommended_quantity"] == 0 for a in rec.json()["allocations"])
