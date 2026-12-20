"""
Replanning Agent (Deterministic Follow-Up Recommendations).

Identifies unfinished verification tasks and outstanding assistance
requirements, then recommends actionable next steps requiring human approval.
"""

TASK_ACTIONS = {
    "team_arrived": (
        "Rescue team arrival pending",
        "Confirm rescue team routing/availability in Resource Coordination and record simulated ETA or request backup from a nearby district.",
    ),
    "medical_support_delivered": (
        "Medical support delivery pending",
        "Prioritize medical team/ambulance recommendation for human approval and confirm whether injured individuals require urgent referral.",
    ),
    "food_delivered": (
        "Food delivery pending",
        "Review Food Supplies stock and shortages; queue an updated ration-pack recommendation for coordinator approval.",
    ),
    "people_accounted_for": (
        "People accounting pending",
        "Perform headcount confirmation covering children, elderly, and injured individuals before marking the incident Resolved.",
    ),
}


def replan_incident(incident: dict, verification: dict) -> dict:
    details = verification.get("verification_details", {}) or {}
    completed_tasks = []
    pending_tasks = []
    recommended_next_steps = []

    for key, (pending_label, next_action) in TASK_ACTIONS.items():
        if details.get(key, False):
            completed_tasks.append(pending_label.replace(" pending", " completed"))
        else:
            pending_tasks.append(pending_label)
            recommended_next_steps.append({
                "task": pending_label,
                "recommended_action": next_action,
                "priority": incident.get("priority") or (
                    incident.get("triage", {}).get("priority")
                    if isinstance(incident.get("triage"), dict)
                    else "Standard"
                ),
            })

    outstanding = (verification.get("outstanding_requirements") or "").strip()
    if outstanding:
        pending_tasks.append(f"Outstanding requirement: {outstanding}")
        recommended_next_steps.append({
            "task": "Outstanding assistance requirements",
            "recommended_action": f"Review and address reported remaining needs: {outstanding}",
            "priority": "Follow-Up",
        })

    replanning_required = len(pending_tasks) > 0

    return {
        "incident_id": incident["incident_id"],
        "verification_status": verification.get("verification_status", "Pending"),
        "replanning_required": replanning_required,
        "completed_tasks": completed_tasks,
        "pending_tasks": pending_tasks,
        "recommended_next_steps": recommended_next_steps,
        "is_simulated": bool(verification.get("is_simulated", True)),
        "message": (
            "Outstanding tasks identified. Human coordinator approval is required before executing next steps."
            if replanning_required
            else "All tracked verification checks are completed with no outstanding requirements logged."
        ),
        "requires_human_approval": True,
    }
