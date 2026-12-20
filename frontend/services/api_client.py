import os
from typing import Any

import requests

API_BASE_URL = os.getenv("FLOODSHIELD_API_URL", "http://127.0.0.1:8000").rstrip("/")


class ApiClientError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _extract_detail(response: requests.Response, fallback: str) -> str:
    try:
        payload = response.json()
        detail = payload.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
        if isinstance(detail, list) and detail:
            first = detail[0]
            if isinstance(first, dict) and first.get("msg"):
                msg = str(first["msg"]).replace("Value error, ", "")
                return msg
    except ValueError:
        pass
    return fallback


def _request(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    token: str | None = None,
    timeout: int = 15,
    public_mode: bool = False,
) -> dict[str, Any]:
    headers: dict[str, str] = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        response = requests.request(
            method=method,
            url=f"{API_BASE_URL}{path}",
            json=json_body,
            params=params,
            headers=headers,
            timeout=timeout,
        )
    except requests.Timeout as exc:
        raise ApiClientError(
            "The service is taking longer than expected to respond. Please try again shortly."
        ) from exc
    except requests.RequestException as exc:
        msg = (
            "We are temporarily unable to process your request. Please try again shortly."
            if public_mode
            else "Unable to reach the FloodShield coordination service. Verify the backend server is running."
        )
        raise ApiClientError(msg) from exc

    if response.status_code >= 400:
        if response.status_code >= 500:
            fallback = (
                "We could not complete your request right now. Please try again shortly."
                if public_mode
                else "A server error occurred while processing the request."
            )
            raise ApiClientError(fallback, status_code=response.status_code)
        fallback = "Request could not be completed. Please check your details and try again."
        raise ApiClientError(
            _extract_detail(response, fallback),
            status_code=response.status_code,
        )

    try:
        return response.json()
    except ValueError as exc:
        raise ApiClientError("Received an unexpected response format.") from exc


# ------------------------------------------------------------------
# PUBLIC CITIZEN API CALLS (No admin data or secrets)
# ------------------------------------------------------------------

def submit_public_report(report_data: dict[str, Any]) -> dict[str, Any]:
    return _request(
        "POST",
        "/api/public/reports",
        json_body=report_data,
        public_mode=True,
    )


def track_public_report(incident_id: str, tracking_token: str) -> dict[str, Any]:
    return _request(
        "POST",
        "/api/public/track",
        json_body={
            "incident_id": incident_id,
            "tracking_token": tracking_token,
        },
        public_mode=True,
    )


# ------------------------------------------------------------------
# AUTHENTICATED ADMIN API CALLS
# ------------------------------------------------------------------

def admin_login(username: str, password: str) -> dict[str, Any]:
    return _request(
        "POST",
        "/api/auth/login",
        json_body={"username": username, "password": password},
    )


def admin_logout(token: str) -> dict[str, Any]:
    return _request("POST", "/api/auth/logout", token=token)


def fetch_current_user(token: str) -> dict[str, Any]:
    return _request("GET", "/api/auth/me", token=token)


def fetch_incidents(
    token: str,
    *,
    search: str | None = None,
    province: str | None = None,
    district: str | None = None,
    priority: str | None = None,
    emergency_type: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    params = {}
    if search:
        params["search"] = search
    if province and province != "All":
        params["province"] = province
    if district and district != "All":
        params["district"] = district
    if priority and priority != "All":
        params["priority"] = priority
    if emergency_type and emergency_type != "All":
        params["emergency_type"] = emergency_type
    if status and status != "All":
        params["status"] = status
    return _request("GET", "/api/incidents/", params=params or None, token=token)


def fetch_incident_detail(token: str, incident_id: str) -> dict[str, Any]:
    return _request("GET", f"/api/incidents/{incident_id}", token=token)


def fetch_incident_map_points(
    token: str,
    *,
    priority: str | None = None,
    province: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if priority and priority != "All":
        params["priority"] = priority
    if province and province != "All":
        params["province"] = province
    return _request("GET", "/api/incidents/map", params=params or None, token=token)


def update_incident_status(token: str, incident_id: str, new_status: str, reason: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"status": new_status}
    if reason:
        body["reason"] = reason
    return _request("PATCH", f"/api/incidents/{incident_id}/status", json_body=body, token=token)


def add_internal_note(token: str, incident_id: str, note: str) -> dict[str, Any]:
    return _request("POST", f"/api/incidents/{incident_id}/notes", json_body={"note": note}, token=token)


def add_public_update(token: str, incident_id: str, message: str) -> dict[str, Any]:
    return _request("POST", f"/api/incidents/{incident_id}/public-updates", json_body={"message": message}, token=token)


def fetch_audit_logs(token: str, limit: int = 100) -> dict[str, Any]:
    return _request("GET", "/api/incidents/audit-logs", params={"limit": limit}, token=token)


def run_incident_triage(token: str, incident_id: str) -> dict[str, Any]:
    return _request("POST", f"/api/incidents/{incident_id}/triage", token=token, timeout=30)


def fetch_users(token: str) -> dict[str, Any]:
    return _request("GET", "/api/auth/users", token=token)


def create_user_account(token: str, payload: dict[str, Any]) -> dict[str, Any]:
    return _request("POST", "/api/auth/users", json_body=payload, token=token)


# ------------------------------------------------------------------
# RESOURCE COORDINATION API CALLS
# ------------------------------------------------------------------

def fetch_resources(
    token: str,
    *,
    province: str | None = None,
    district: str | None = None,
    category: str | None = None,
    inventory_source: str | None = None,
) -> dict[str, Any]:
    params = {}
    if province and province != "All":
        params["province"] = province
    if district and district != "All":
        params["district"] = district
    if category and category != "All":
        params["category"] = category
    if inventory_source and inventory_source != "All":
        params["inventory_source"] = inventory_source
    return _request("GET", "/api/resources/", params=params or None, token=token)


def add_resource_item(token: str, payload: dict[str, Any]) -> dict[str, Any]:
    return _request("POST", "/api/resources/", json_body=payload, token=token)


def update_resource_item(token: str, resource_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    return _request("PATCH", f"/api/resources/{resource_id}", json_body=payload, token=token)


def generate_resource_recommendations(token: str, incident_id: str) -> dict[str, Any]:
    return _request("POST", f"/api/resources/recommend/{incident_id}", token=token, timeout=30)


def fetch_allocations(
    token: str,
    *,
    incident_id: str | None = None,
    approval_status: str | None = None,
) -> dict[str, Any]:
    params = {}
    if incident_id:
        params["incident_id"] = incident_id
    if approval_status and approval_status != "All":
        params["approval_status"] = approval_status
    return _request("GET", "/api/resources/allocations", params=params or None, token=token)


def review_allocation(
    token: str,
    allocation_id: int,
    decision: str,
    review_notes: str | None = None,
    override_quantity: int | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"decision": decision}
    if review_notes:
        body["review_notes"] = review_notes
    if override_quantity is not None:
        body["override_quantity"] = int(override_quantity)
    return _request("POST", f"/api/resources/allocations/{allocation_id}/review", json_body=body, token=token)


def update_allocation_milestone(
    token: str,
    allocation_id: int,
    milestone_status: str,
    notes: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"milestone_status": milestone_status}
    if notes:
        body["notes"] = notes
    return _request("PATCH", f"/api/resources/allocations/{allocation_id}/milestone", json_body=body, token=token)


# ------------------------------------------------------------------
# VERIFICATION & REPLANNING API CALLS
# ------------------------------------------------------------------

def submit_verification(token: str, incident_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return _request("POST", f"/api/incidents/{incident_id}/verify", json_body=payload, token=token)


def fetch_verifications(token: str, incident_id: str) -> dict[str, Any]:
    return _request("GET", f"/api/incidents/{incident_id}/verifications", token=token)


def run_replanning(token: str, incident_id: str) -> dict[str, Any]:
    return _request("POST", f"/api/incidents/{incident_id}/replan", token=token, timeout=30)


# ------------------------------------------------------------------
# HISTORICAL FLOOD INTELLIGENCE API CALLS
# ------------------------------------------------------------------

def fetch_flood_summary(token: str) -> dict[str, Any]:
    return _request("GET", "/api/flood/summary", token=token)


def fetch_flood_trends(token: str, province: str | None = None) -> dict[str, Any]:
    params = {"province": province} if province and province != "All" else None
    return _request("GET", "/api/flood/trends", params=params, token=token)


def fetch_flood_provinces(token: str, year: int | None = None) -> list[dict[str, Any]]:
    params = {"year": year} if year else None
    return _request("GET", "/api/flood/provinces", params=params, token=token)  # type: ignore[return-value]


def fetch_flood_districts(
    token: str,
    province: str | None = None,
    district: str | None = None,
    year: int | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {}
    if province and province != "All":
        params["province"] = province
    if district and district != "All":
        params["district"] = district
    if year:
        params["year"] = year
    return _request("GET", "/api/flood/districts", params=params or None, token=token)  # type: ignore[return-value]


def fetch_top_districts(
    token: str,
    year: int | None = None,
    province: str | None = None,
    limit: int = 15,
) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": limit}
    if year:
        params["year"] = year
    if province and province != "All":
        params["province"] = province
    return _request("GET", "/api/flood/top-districts", params=params, token=token)


def fetch_flood_tehsils(
    token: str,
    province: str | None = None,
    district: str | None = None,
    year: int | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {}
    if province and province != "All":
        params["province"] = province
    if district and district != "All":
        params["district"] = district
    if year:
        params["year"] = year
    return _request("GET", "/api/flood/tehsils", params=params or None, token=token)  # type: ignore[return-value]


def fetch_flood_dictionary(token: str) -> dict[str, Any]:
    return _request("GET", "/api/flood/dictionary", token=token)


def fetch_flood_geojson(
    token: str,
    level: str = "district",
    year: int = 2022,
    province: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {"level": level, "year": year}
    if province and province != "All":
        params["province"] = province
    return _request("GET", "/api/flood/geojson", params=params, token=token, timeout=30)


# ------------------------------------------------------------------
# MULTI-AGENT AI COORDINATION API CALLS
# ------------------------------------------------------------------

def fetch_agent_status(token: str) -> dict[str, Any]:
    return _request("GET", "/api/agents/status", token=token)


def fetch_incident_clusters(token: str) -> dict[str, Any]:
    return _request("GET", "/api/agents/clusters", token=token)


def run_ai_orchestration(token: str, incident_id: str, include_llm_summary: bool = True) -> dict[str, Any]:
    return _request(
        "POST",
        f"/api/agents/orchestrate/{incident_id}",
        params={"include_llm_summary": str(include_llm_summary).lower()},
        token=token,
        timeout=45,
    )
