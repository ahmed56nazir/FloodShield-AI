import math

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.agents.replanning_agent import replan_incident
from backend.agents.resource_agent import recommend_resources
from backend.agents.triage_agent import assess_incident
from backend.agents.verification_agent import verify_response
from backend.services.flood_data import get_area_centroids
from backend.api.incident_models import (
    EmergencyReport,
    IncidentStatusUpdate,
    InternalNoteCreate,
    PublicUpdateCreate,
    VerificationUpdate,
)
from backend.core.security import get_client_ip, require_permission
from backend.database.db import (
    add_internal_note,
    add_public_update,
    create_incident_atomic,
    get_audit_logs,
    get_incident_by_id,
    get_incident_history,
    get_internal_notes,
    get_public_updates,
    get_verification_records,
    load_incidents,
    record_audit_log,
    record_incident_history,
    save_incident,
    save_verification_record,
    utc_now_iso,
)

router = APIRouter(
    prefix="/api/incidents",
    tags=["Admin Emergency Management"],
)


def _effective_priority(incident: dict) -> str:
    triage = incident.get("triage")
    if isinstance(triage, dict) and triage.get("priority"):
        return str(triage["priority"])
    if incident.get("priority"):
        return str(incident["priority"])
    return "Unassessed"


def _matches_filters(
    incident: dict,
    search: str | None,
    province: str | None,
    district: str | None,
    priority: str | None,
    emergency_type: str | None,
    incident_status: str | None,
) -> bool:
    if province and str(incident.get("province", "")).lower() != province.strip().lower():
        return False
    if district and str(incident.get("district", "")).lower() != district.strip().lower():
        return False
    if priority and _effective_priority(incident).lower() != priority.strip().lower():
        return False
    if emergency_type and str(incident.get("emergency_type", "")).lower() != emergency_type.strip().lower():
        return False
    if incident_status and str(incident.get("status", "")).lower() != incident_status.strip().lower():
        return False
    if search:
        term = search.strip().lower()
        haystack = " ".join([
            str(incident.get("incident_id", "")),
            str(incident.get("reporter_name", "")),
            str(incident.get("province", "")),
            str(incident.get("district", "")),
            str(incident.get("tehsil_village", "")),
            str(incident.get("location", "")),
            str(incident.get("emergency_type", "")),
            str(incident.get("description", "")),
        ]).lower()
        if term not in haystack:
            return False
    return True


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_incident(
    report: EmergencyReport,
    request: Request,
    current_user: dict = Depends(require_permission("update_incident_status")),
):
    """Authorized staff creation of an incident record (protected)."""
    payload = report.model_dump(exclude={"idempotency_key"})
    incident, was_created = create_incident_atomic(
        incident_payload=payload,
        idempotency_key=report.idempotency_key,
        actor_username=current_user["username"],
        actor_role=current_user["role"],
    )

    if was_created:
        record_audit_log(
            actor_username=current_user["username"],
            actor_user_id=current_user["user_id"],
            actor_role=current_user["role"],
            action="admin_incident_created",
            resource_type="incident",
            resource_id=incident["incident_id"],
            ip_address=get_client_ip(request),
        )

    return {
        "message": "Emergency report received successfully" if was_created else "Duplicate submission ignored",
        "duplicate_prevented": not was_created,
        "incident": incident,
    }


@router.get("/")
def get_incidents(
    search: str | None = Query(default=None, max_length=120),
    province: str | None = Query(default=None, max_length=60),
    district: str | None = Query(default=None, max_length=100),
    priority: str | None = Query(default=None, max_length=32),
    emergency_type: str | None = Query(default=None, max_length=60),
    incident_status: str | None = Query(default=None, alias="status", max_length=40),
    current_user: dict = Depends(require_permission("view_incidents")),
):
    """List emergency incidents with optional search and multi-field filters."""
    all_incidents = load_incidents()
    filtered = [
        item for item in all_incidents
        if _matches_filters(item, search, province, district, priority, emergency_type, incident_status)
    ]
    return {
        "total_incidents": len(all_incidents),
        "filtered_count": len(filtered),
        "incidents": filtered,
    }


# Defined BEFORE /{incident_id} so static paths are never captured as incident IDs.
@router.get("/map")
def get_incidents_map(
    priority: str | None = Query(default=None, max_length=32),
    province: str | None = Query(default=None, max_length=60),
    current_user: dict = Depends(require_permission("view_incidents")),
):
    """
    Return incident points geocoded to real EPSG:4326 district centroids from
    districts_flood_analysis.gpkg (no fabricated coordinates). When multiple
    reports share a district, applies a small deterministic spiral offset so
    every report remains clickable on the map.
    """
    district_centers, province_centers = get_area_centroids()
    pakistan_center = (30.3753, 69.3451)

    all_incidents = load_incidents()
    filtered = [
        item for item in all_incidents
        if _matches_filters(item, None, province, None, priority, None, None)
    ]

    # Count occurrences per coordinate bucket to separate stacked markers.
    seen_counts: dict[tuple[float, float], int] = {}
    points = []
    unmatched_count = 0

    for inc in filtered:
        dist_key = str(inc.get("district", "")).strip().lower()
        prov_key = str(inc.get("province", "")).strip().lower()

        if dist_key in district_centers:
            base_lat, base_lon = district_centers[dist_key]
            precision = "District center (EPSG:4326)"
        elif prov_key in province_centers:
            base_lat, base_lon = province_centers[prov_key]
            precision = "Province center (district not matched)"
            unmatched_count += 1
        else:
            base_lat, base_lon = pakistan_center
            precision = "National fallback center"
            unmatched_count += 1

        bucket = (round(base_lat, 4), round(base_lon, 4))
        idx = seen_counts.get(bucket, 0)
        seen_counts[bucket] = idx + 1

        if idx == 0:
            lat, lon = base_lat, base_lon
            offset_applied = False
        else:
            angle = idx * 2.39996  # golden angle in radians
            radius = 0.045 * math.sqrt(idx)
            lat = round(base_lat + radius * math.sin(angle), 5)
            lon = round(base_lon + radius * math.cos(angle), 5)
            offset_applied = True

        points.append({
            "incident_id": inc.get("incident_id"),
            "province": inc.get("province"),
            "district": inc.get("district"),
            "location": inc.get("location"),
            "emergency_type": inc.get("emergency_type"),
            "priority": _effective_priority(inc),
            "status": inc.get("status", "Received"),
            "people_affected": int(inc.get("people_affected", 0) or 0),
            "people_injured": int(inc.get("people_injured", 0) or 0),
            "needs": inc.get("needs", []),
            "created_at": inc.get("created_at"),
            "lat": lat,
            "lon": lon,
            "coord_precision": precision,
            "marker_offset": offset_applied,
        })

    return {
        "total_mapped": len(points),
        "unmatched_districts": unmatched_count,
        "points": points,
    }


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: dict = Depends(require_permission("view_audit_logs")),
):
    return {"logs": get_audit_logs(limit=limit)}


@router.get("/{incident_id}")
def get_incident_detail(
    incident_id: str,
    current_user: dict = Depends(require_permission("view_incidents")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    return {
        "incident": incident,
        "priority": _effective_priority(incident),
        "internal_notes": get_internal_notes(incident_id),
        "public_updates": get_public_updates(incident_id),
        "history": get_incident_history(incident_id),
    }


@router.get("/{incident_id}/history")
def get_incident_history_endpoint(
    incident_id: str,
    current_user: dict = Depends(require_permission("view_incidents")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    return {"incident_id": incident_id, "history": get_incident_history(incident_id)}


@router.patch("/{incident_id}/status")
def update_incident_status(
    incident_id: str,
    payload: IncidentStatusUpdate,
    request: Request,
    current_user: dict = Depends(require_permission("update_incident_status")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    old_status = incident.get("status", "Received")
    new_status = payload.status

    # Enforce strict verification gate before resolving any incident.
    if new_status == "Resolved":
        verification = incident.get("verification")
        is_verified = (
            isinstance(verification, dict)
            and verification.get("verification_status") == "Resolved"
        )
        if not is_verified:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Cannot mark incident as Resolved without completed verification. "
                    "All 4 verification checks must be completed first."
                ),
            )

    incident["status"] = new_status
    incident["updated_at"] = utc_now_iso()
    save_incident(incident)

    details = payload.reason or f"Status updated from {old_status} to {new_status}."
    record_incident_history(
        incident_id=incident_id,
        action="status_updated",
        from_status=old_status,
        to_status=new_status,
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        details=details,
    )
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="incident_status_updated",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
        details={"from_status": old_status, "to_status": new_status, "reason": payload.reason},
    )

    return {
        "message": f"Incident status updated to '{new_status}'.",
        "incident_id": incident_id,
        "from_status": old_status,
        "status": new_status,
    }


@router.post("/{incident_id}/notes", status_code=status.HTTP_201_CREATED)
def create_internal_note(
    incident_id: str,
    payload: InternalNoteCreate,
    request: Request,
    current_user: dict = Depends(require_permission("add_internal_notes")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    note_record = add_internal_note(
        incident_id=incident_id,
        note=payload.note,
        author_username=current_user["username"],
        author_role=current_user["role"],
    )
    record_incident_history(
        incident_id=incident_id,
        action="internal_note_added",
        from_status=incident.get("status"),
        to_status=incident.get("status"),
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        details="Authorized internal note added.",
    )
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="internal_note_added",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
    )
    return {"message": "Internal note added.", "note": note_record}


@router.post("/{incident_id}/public-updates", status_code=status.HTTP_201_CREATED)
def create_public_update(
    incident_id: str,
    payload: PublicUpdateCreate,
    request: Request,
    current_user: dict = Depends(require_permission("add_public_updates")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    update_record = add_public_update(
        incident_id=incident_id,
        message=payload.message,
        status_snapshot=incident.get("status", "Received"),
        created_by=current_user["username"],
    )
    record_incident_history(
        incident_id=incident_id,
        action="public_update_published",
        from_status=incident.get("status"),
        to_status=incident.get("status"),
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        details="Citizen-facing public update published.",
    )
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="public_update_published",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
    )
    return {"message": "Public update published.", "update": update_record}


@router.post("/{incident_id}/triage")
def triage_incident(
    incident_id: str,
    request: Request,
    current_user: dict = Depends(require_permission("run_triage")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    old_status = incident.get("status", "Received")
    assessment = assess_incident(incident)

    incident["triage"] = assessment
    if isinstance(assessment, dict):
        incident["priority"] = assessment.get("priority")
    if old_status in {"Received", "Under Assessment", "Critical", "High", "Medium", "Low"}:
        incident["status"] = "Prioritized"
    incident["updated_at"] = utc_now_iso()

    save_incident(incident)
    record_incident_history(
        incident_id=incident_id,
        action="triage_completed",
        from_status=old_status,
        to_status=incident["status"],
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        details=f"Priority assessed as {incident.get('priority', 'Unknown')} (score {assessment.get('score', 'N/A')}).",
    )
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="incident_triaged",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
        details={"priority": _effective_priority(incident)},
    )

    return {
        "message": "Incident triage completed successfully",
        "incident_id": incident_id,
        "priority": incident.get("priority"),
        "incident_status": incident["status"],
        "assessment": assessment,
    }


@router.post("/{incident_id}/resources")
def get_resource_recommendations(
    incident_id: str,
    request: Request,
    current_user: dict = Depends(require_permission("recommend_resources")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    assessment = incident.get("triage")
    if not isinstance(assessment, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please complete incident triage first",
        )

    recommendations = recommend_resources(incident, assessment)
    incident["resource_recommendations"] = recommendations
    incident["updated_at"] = utc_now_iso()

    save_incident(incident)
    record_incident_history(
        incident_id=incident_id,
        action="resources_recommended",
        from_status=incident.get("status"),
        to_status=incident.get("status"),
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        details="AI resource recommendations generated (awaiting human approval).",
    )
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="resources_recommended",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
    )

    return recommendations


@router.get("/{incident_id}/verifications")
def get_incident_verifications(
    incident_id: str,
    current_user: dict = Depends(require_permission("view_incidents")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    return {
        "incident_id": incident_id,
        "records": get_verification_records(incident_id),
    }


@router.post("/{incident_id}/verify")
def verify_incident(
    incident_id: str,
    update: VerificationUpdate,
    request: Request,
    current_user: dict = Depends(require_permission("verify_response")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    old_status = incident.get("status")
    verification = verify_response(
        team_arrived=update.team_arrived,
        medical_support_delivered=update.medical_support_delivered,
        food_delivered=update.food_delivered,
        people_accounted_for=update.people_accounted_for,
        outstanding_requirements=update.outstanding_requirements,
        is_simulated=update.is_simulated,
    )

    record = save_verification_record(
        incident_id=incident_id,
        verification=verification,
        notes=update.notes,
        verified_by=current_user["username"],
        verified_role=current_user["role"],
    )

    incident["verification"] = verification
    incident["status"] = verification["verification_status"]
    incident["updated_at"] = utc_now_iso()

    save_incident(incident)
    sim_label = " [Simulated]" if update.is_simulated else ""
    record_incident_history(
        incident_id=incident_id,
        action="verification_updated",
        from_status=old_status,
        to_status=incident["status"],
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        details=f"{verification['completed_checks']}/{verification['total_checks']} checks completed{sim_label}.",
    )
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="incident_verified",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
        details={"verification_status": incident["status"], "is_simulated": update.is_simulated},
    )

    return {
        "message": "Incident verification completed",
        "incident_id": incident_id,
        "verification": verification,
        "record": record,
        "incident_status": incident["status"],
    }


@router.post("/{incident_id}/replan")
def replan_incident_endpoint(
    incident_id: str,
    request: Request,
    current_user: dict = Depends(require_permission("run_replan")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    verification = incident.get("verification")
    if not isinstance(verification, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please verify the incident before replanning",
        )

    result = replan_incident(incident, verification)
    incident["replanning"] = result
    incident["updated_at"] = utc_now_iso()

    save_incident(incident)
    record_incident_history(
        incident_id=incident_id,
        action="replanning_completed",
        from_status=incident.get("status"),
        to_status=incident.get("status"),
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        details=f"{len(result.get('pending_tasks', []))} pending task(s) identified.",
    )
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="incident_replanned",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
    )

    return {
        "message": "Incident replanning completed",
        "replanning": result,
    }
