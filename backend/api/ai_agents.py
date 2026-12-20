from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.agents.clustering_agent import cluster_incidents
from backend.agents.orchestrator import run_coordination_pipeline
from backend.core.config import get_groq_model
from backend.core.security import get_client_ip, require_permission
from backend.database.db import get_incident_by_id, load_incidents, record_audit_log
from backend.services.groq_service import is_groq_configured

router = APIRouter(prefix="/api/agents", tags=["Multi-Agent AI Coordination"])


@router.get("/status")
def agent_system_status(
    current_user: dict = Depends(require_permission("view_dashboard")),
):
    """Report pipeline architecture & Groq integration status (never exposes API keys)."""
    configured = is_groq_configured()
    return {
        "workflow": [
            "Citizen Report",
            "Intake Agent",
            "Triage Agent",
            "Incident Clustering",
            "Resource Agent",
            "Human Approval",
            "Verification Agent",
            "Replanning Agent",
        ],
        "groq_configured": configured,
        "groq_model": get_groq_model() if configured else None,
        "summary_mode": "Groq LLM + Deterministic Fallback" if configured else "Deterministic Only",
        "safety_policy": {
            "deterministic_safety_rules": True,
            "llm_can_override_priority": False,
            "auto_merge_clusters": False,
            "human_approval_mandatory": True,
        },
    }


@router.get("/clusters")
def get_incident_clusters(
    current_user: dict = Depends(require_permission("view_incidents")),
):
    incidents = load_incidents()
    return cluster_incidents(incidents)


@router.post("/orchestrate/{incident_id}")
def orchestrate_incident(
    incident_id: str,
    request: Request,
    include_llm_summary: bool = Query(default=True),
    current_user: dict = Depends(require_permission("run_triage")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")

    result = run_coordination_pipeline(
        incident=incident,
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        include_llm_summary=include_llm_summary,
    )

    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="ai_pipeline_executed",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
        details={"priority": result["priority"], "allocations_queued": result["allocations_queued"]},
    )
    return result
