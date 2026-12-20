from fastapi import APIRouter, HTTPException, Request, status

from backend.api.incident_models import EmergencyReport, TrackReportRequest
from backend.core.security import (
    generate_tracking_token,
    get_client_ip,
    hash_token,
    verify_token_hash,
)
from backend.database.db import (
    create_incident_atomic,
    get_incident_by_id,
    get_public_updates,
    get_tracking_token_hash,
    record_audit_log,
)

router = APIRouter(prefix="/api/public", tags=["Public Citizen Portal"])

# Map internal workflow statuses to citizen-friendly public status & progress %.
_PUBLIC_STATUS_MAP = {
    "Received": ("Report Received", 15, "Your report has been received and logged for review."),
    "Under Assessment": ("Under Review", 30, "An authorized coordinator is reviewing your report."),
    "Prioritized": ("Under Review", 45, "Your report has been reviewed and queued for coordination."),
    "Awaiting Approval": ("Coordinating Response", 60, "Response planning is underway."),
    "Response Initiated": ("Response In Progress", 75, "Response coordination has been initiated (demonstration mode)."),
    "Partially Completed": ("Response In Progress", 85, "Initial response actions have been recorded; follow-up continues."),
    "Resolved": ("Resolved", 100, "All tracked response milestones have been marked completed (demonstration mode)."),
    "Pending": ("Under Review", 40, "Your report is actively awaiting further response coordination."),
    "Critical": ("Under Review", 45, "Your report has been logged and flagged for coordinator review."),
    "High": ("Under Review", 45, "Your report has been logged and flagged for coordinator review."),
    "Medium": ("Under Review", 40, "Your report has been logged for coordinator review."),
    "Low": ("Report Received", 25, "Your report has been logged for review."),
}


def _build_citizen_summary(incident: dict, updates: list[dict] | None = None) -> dict:
    internal_status = incident.get("status", "Received")
    public_status, progress_pct, default_guidance = _PUBLIC_STATUS_MAP.get(
        internal_status,
        ("Report Received", 20, "Your report has been received for review."),
    )

    location_parts = [
        incident.get("tehsil_village"),
        incident.get("location"),
        incident.get("district"),
        incident.get("province"),
    ]
    submitted_location = ", ".join(part for part in location_parts if part)

    formatted_updates = []
    for item in (updates or []):
        formatted_updates.append({
            "timestamp": item.get("created_at"),
            "status": _PUBLIC_STATUS_MAP.get(item.get("status_snapshot") or "", (public_status,))[0],
            "message": item.get("message"),
        })

    if not formatted_updates:
        formatted_updates.append({
            "timestamp": incident.get("created_at"),
            "status": public_status,
            "message": default_guidance,
        })

    return {
        "reference_number": incident["incident_id"],
        "submitted_location": submitted_location,
        "emergency_category": incident.get("emergency_type"),
        "submitted_at": incident.get("created_at"),
        "public_status": public_status,
        "progress_percent": progress_pct,
        "general_progress": default_guidance,
        "public_updates": formatted_updates,
        "disclaimer": (
            "Demonstration system: Submitting or tracking a report does not dispatch "
            "real-world emergency services. For life-threatening emergencies in Pakistan, "
            "call Rescue 1122 or local emergency authorities immediately."
        ),
    }


@router.post("/reports", status_code=status.HTTP_201_CREATED)
def submit_public_report(report: EmergencyReport, request: Request):
    """
    Submit a citizen emergency report.
    Returns a unique incident reference and a ONE-TIME private tracking token.
    Never exposes system totals, other reports, or internal scoring.
    """
    payload = report.model_dump(exclude={"idempotency_key"})
    tracking_token = generate_tracking_token()
    tracking_hash = hash_token(tracking_token)

    incident, was_created = create_incident_atomic(
        incident_payload=payload,
        tracking_token_hash=tracking_hash,
        idempotency_key=report.idempotency_key,
        actor_username="citizen",
        actor_role="public",
        public_message="Your emergency report has been securely recorded for coordinator review.",
    )

    if not was_created:
        return {
            "message": "This report was already received earlier. No duplicate was created.",
            "duplicate_prevented": True,
            "receipt": {
                "reference_number": incident["incident_id"],
                "submitted_at": incident.get("created_at"),
                "emergency_category": incident.get("emergency_type"),
                "public_status": "Report Received",
            },
            "tracking_token": None,
        }

    record_audit_log(
        actor_username="public_citizen",
        actor_role="public",
        action="public_report_submitted",
        resource_type="incident",
        resource_id=incident["incident_id"],
        ip_address=get_client_ip(request),
    )

    return {
        "message": "Emergency report submitted successfully.",
        "duplicate_prevented": False,
        "receipt": {
            "reference_number": incident["incident_id"],
            "submitted_at": incident.get("created_at"),
            "province": incident.get("province"),
            "district": incident.get("district"),
            "location": incident.get("location"),
            "emergency_category": incident.get("emergency_type"),
            "people_affected": incident.get("people_affected"),
            "public_status": "Report Received",
        },
        # Shown ONCE at submission time; only its SHA-256 hash is stored in SQLite.
        "tracking_token": tracking_token,
        "disclaimer": (
            "Save your Reference Number and Private Tracking Token securely. "
            "For your privacy, the token cannot be recovered if lost. "
            "This is a demonstration platform and does not dispatch real emergency teams."
        ),
    }


@router.post("/track")
def track_public_report(payload: TrackReportRequest):
    """
    Securely track a single citizen report.
    Requires BOTH reference number AND private tracking token.
    Returns uniform 404 on invalid credentials to prevent ID enumeration.
    """
    stored_hash = get_tracking_token_hash(payload.incident_id)
    if not stored_hash or not verify_token_hash(payload.tracking_token, stored_hash):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching report found for that Reference Number and Tracking Token.",
        )

    incident = get_incident_by_id(payload.incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching report found for that Reference Number and Tracking Token.",
        )

    updates = get_public_updates(payload.incident_id)
    return {"report": _build_citizen_summary(incident, updates)}
