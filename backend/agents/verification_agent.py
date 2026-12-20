"""
Verification Agent (Deterministic Milestone Evaluation).

Evaluates 4 response verification checks and classifies the incident response
as Pending, Partially Completed, or Resolved. Demonstration records are
clearly labelled as simulated.
"""

TASK_LABELS = {
    "team_arrived": "Rescue team arrival",
    "medical_support_delivered": "Medical assistance delivery",
    "food_delivered": "Food delivery",
    "people_accounted_for": "People accounted for",
}


def verify_response(
    team_arrived: bool,
    medical_support_delivered: bool,
    food_delivered: bool,
    people_accounted_for: bool,
    outstanding_requirements: str | None = None,
    is_simulated: bool = True,
) -> dict:
    checks = {
        "team_arrived": bool(team_arrived),
        "medical_support_delivered": bool(medical_support_delivered),
        "food_delivered": bool(food_delivered),
        "people_accounted_for": bool(people_accounted_for),
    }

    completed_tasks = [TASK_LABELS[k] for k, done in checks.items() if done]
    pending_tasks = [TASK_LABELS[k] for k, done in checks.items() if not done]

    completed = len(completed_tasks)
    total = len(checks)
    progress_percent = int(round((completed / total) * 100)) if total else 0

    if completed == total:
        status = "Resolved"
    elif completed >= 2:
        status = "Partially Completed"
    else:
        status = "Pending"

    cleaned_outstanding = (outstanding_requirements or "").strip() or None
    requires_replanning = (status != "Resolved") or bool(cleaned_outstanding)

    return {
        "verification_status": status,
        "completed_checks": completed,
        "total_checks": total,
        "progress_percent": progress_percent,
        "verification_details": checks,
        "completed_tasks": completed_tasks,
        "pending_tasks": pending_tasks,
        "outstanding_requirements": cleaned_outstanding,
        "requires_replanning": requires_replanning,
        "is_simulated": bool(is_simulated),
        "note": (
            "Simulated demonstration verification only. No real-world dispatch or delivery has been confirmed."
            if is_simulated
            else "Coordinator-entered verification record."
        ),
    }
