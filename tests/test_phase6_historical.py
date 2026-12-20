import pytest
from fastapi.testclient import TestClient

from backend.core.security import hash_password
from backend.database.db import db_session, initialize_database, utc_now_iso
from backend.main import app


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_phase6.db"
    monkeypatch.setenv("FLOODSHIELD_DB_PATH", str(db_file))
    initialize_database()

    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            ("analyst", "Analyst", "analyst@example.org", hash_password("AnalystPass123!"), "readonly_analyst", now, now),
        )
    return TestClient(app)


def _login(client: TestClient) -> dict:
    r = client.post("/api/auth/login", json={"username": "analyst", "password": "AnalystPass123!"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_historical_endpoints_require_auth(env):
    client = env
    for path in (
        "/api/flood/summary",
        "/api/flood/trends",
        "/api/flood/provinces",
        "/api/flood/districts",
        "/api/flood/top-districts",
        "/api/flood/tehsils",
        "/api/flood/dictionary",
        "/api/flood/geojson",
    ):
        assert client.get(path).status_code == 401, path


def test_historical_summary_trends_top_districts_tehsils_and_dictionary(env):
    client = env
    headers = _login(client)

    summary = client.get("/api/flood/summary", headers=headers).json()
    assert summary["total_districts"] == 160
    assert summary["total_tehsils"] == 577
    assert summary["years_available"] == [2022, 2023, 2024, 2025]
    assert "Historical" in summary["data_classification"]
    assert any("cloud cover" in lim.lower() for lim in summary["limitations"])

    trends = client.get("/api/flood/trends", headers=headers).json()["trends"]
    assert len(trends) == 4
    assert {t["year"] for t in trends} == {2022, 2023, 2024, 2025}

    provinces = client.get("/api/flood/provinces", params={"year": 2022}, headers=headers).json()
    assert len(provinces) == 7

    top = client.get("/api/flood/top-districts", params={"year": 2022, "limit": 10}, headers=headers).json()["districts"]
    assert len(top) == 10
    assert top[0]["pct_flooded"] >= top[-1]["pct_flooded"]

    tehsils = client.get("/api/flood/tehsils", params={"province": "Sindh", "year": 2022}, headers=headers).json()
    assert len(tehsils) > 0
    assert all(t["province_name"] == "Sindh" and t["year"] == 2022 for t in tehsils)

    dictionary = client.get("/api/flood/dictionary", headers=headers).json()["variables"]
    assert len(dictionary) == 13


def test_geopackage_geojson_endpoints_return_real_polygons(env):
    client = env
    headers = _login(client)

    dist_geo = client.get("/api/flood/geojson", params={"level": "district", "year": 2022}, headers=headers)
    assert dist_geo.status_code == 200
    d_body = dist_geo.json()
    assert d_body["type"] == "FeatureCollection"
    assert len(d_body["features"]) == 160
    assert d_body["features"][0]["geometry"]["type"] in ("Polygon", "MultiPolygon")

    teh_geo = client.get("/api/flood/geojson", params={"level": "tehsil", "year": 2022, "province": "Sindh"}, headers=headers)
    assert teh_geo.status_code == 200
    t_body = teh_geo.json()
    assert t_body["type"] == "FeatureCollection"
    assert len(t_body["features"]) > 0
    assert all(f["properties"]["province_name"] == "Sindh" for f in t_body["features"])
