"""
Multi-Agent Coordination Orchestrator.

Coordinates the FloodShield AI workflow deterministically:
Citizen Report
  → Intake Agent
  → Triage Agent
  → Incident Clustering (human review only, never auto-merged)
  → Resource Agent (queued for mandatory Human Approval)
  → Optional Groq Advisory Summary (cannot override safety rules)
  → [Pauses at Human Approval Gate]
  → Verification Agent & Replanning Agent (when verification exists)
"""

from backend.agents.clustering_agent import cluster_incidents
from backend.agents.intake_agent import process_intake
from backend.agents.replanning_agent import replan_incident
from backend.agents.resource_agent import recommend_resources
from backend.agents.triage_agent import assess_incident
from backend.database.db import (
    load_incidents,
    record_incident_history,
    save_allocation_recommendations,
    save_incident,
    utc_now_iso,
)
from backend.services.groq_service import generate_executive_summary


def run_coordination_pipeline(
    incident: dict,
    actor_username: str,
    actor_role: str,
    include_llm_summary: bool = True,
) -> dict:
    incident_id = incident["incident_id"]
    trace = []

    # 1. Intake Agent
    intake = process_intake(incident)
    trace.append({
        "stage": "Intake Agent",
        "status": "Completed" if intake["valid"] else "Flagged",
        "detail": f"Validated & structured report; {len(intake['detected_risk_keywords'])} risk keyword(s) detected.",
    })

    # 2. Triage Agent (deterministic — authoritative safety calculation)
    old_status = incident.get("status", "Received")
    triage = assess_incident(incident)
    incident["intake"] = intake
    incident["triage"] = triage
    incident["priority"] = triage["priority"]
    trace.append({
        "stage": "Triage Agent",
        "status": "Completed",
        "detail": f"Deterministic priority: {triage['priority']} (score {triage['score']}).",
    })

    # 3. Incident Clustering (read-only grouping, NEVER auto-merged)
    all_incidents = load_incidents()
    clusters = cluster_incidents(all_incidents, target_incident_id=incident_id)
    tc = clusters.get("target_cluster")
    trace.append({
        "stage": "Incident Clustering",
        "status": "Review Flagged" if tc else "No Cluster",
        "detail": (
            f"Found {tc['incident_count']} potentially related report(s) in {tc['district']} ({tc['cluster_id']}). Not auto-merged."
            if tc
            else "No duplicate/nearby geographic cluster detected."
        ),
    })

    # 4. Resource Agent -> saved strictly as Pending Approval
    resources = recommend_resources(incident, triage)
    allocations = save_allocation_recommendations(
        incident_id=incident_id,
        recommendations=resources["recommendations"],
        requested_by=actor_username,
    )
    incident["resource_recommendations"] = resources
    trace.append({
        "stage": "Resource Agent",
        "status": "Queued for Approval",
        "detail": f"Generated {len(allocations)} recommendation(s); {resources['shortage_count']} shortage(s). Awaiting human approval.",
    })

    # 5. Mandatory Human Approval Gate (pipeline intentionally halts operational dispatch here)
    if old_status in {"Received", "Under Assessment", "Prioritized", "Critical", "High", "Medium", "Low"}:
        incident["status"] = "Awaiting Approval" if allocations else "Prioritized"
    trace.append({
        "stage": "Human Approval Gate",
        "status": "Waiting",
        "detail": "Execution paused. Authorized administrator approval is mandatory before simulated allocation.",
    })

    # 6. Verification & Replanning snapshot (if verification already recorded)
    verification = incident.get("verification")
    replan_result = None
    if isinstance(verification, dict):
        replan_result = replan_incident(incident, verification)
        incident["replanning"] = replan_result
        trace.append({
            "stage": "Verification & Replanning",
            "status": verification.get("verification_status", "Pending"),
            "detail": f"{len(replan_result.get('pending_tasks', []))} pending task(s) tracked.",
        })
    else:
        trace.append({
            "stage": "Verification & Replanning",
            "status": "Pending Field Record",
            "detail": "Awaiting coordinator verification checklist submission.",
        })

    # 7. Optional Groq Advisory Summary (strictly non-authoritative)
    executive_summary = None
    if include_llm_summary:
        executive_summary = generate_executive_summary(
            incident=incident,
            intake=intake,
            triage=triage,
            cluster_info=clusters,
            resource_summary=resources,
        )
        incident["ai_summary"] = executive_summary
        trace.append({
            "stage": "Advisory Summary",
            "status": "Groq LLM" if executive_summary["llm_used"] else "Deterministic Fallback",
            "detail": "Advisory text only; deterministic priority and safety rules unchanged.",
        })

    incident["updated_at"] = utc_now_iso()
    save_incident(incident)

    record_incident_history(
        incident_id=incident_id,
        action="ai_pipeline_executed",
        from_status=old_status,
        to_status=incident["status"],
        actor_username=actor_username,
        actor_role=actor_role,
        details=f"Orchestrated Intake→Triage ({triage['priority']})→Clustering→Resources ({len(allocations)} queued).",
    )

    return {
        "incident_id": incident_id,
        "incident_status": incident["status"],
        "priority": triage["priority"],
        "llm_cannot_override_safety": True,
        "requires_human_approval": True,
        "pipeline_trace": trace,
        "intake": intake,
        "triage": triage,
        "clustering": clusters,
        "resources": resources,
        "allocations_queued": len(allocations),
        "replanning": replan_result,
        "executive_summary": executive_summary,
    }
