
def assess_incident(incident):
    """
    Assign an emergency priority using transparent triage rules.
    This is a demonstration decision-support tool, not a substitute
    for professional emergency assessment.
    """

    people_affected = incident.get("people_affected", 0)
    children = incident.get("children", 0)
    elderly = incident.get("elderly", 0)
    injured = incident.get("people_injured", 0)

    emergency_type = incident.get("emergency_type", "").lower()
    needs = [need.lower() for need in incident.get("needs", [])]

    score = 0
    reasons = []

    # Immediate life-threatening indicators
    if injured > 0:
        score += 5
        reasons.append("People reported injured")

    if "trapped" in emergency_type:
        score += 5
        reasons.append("People reported trapped")

    if "rescue boat" in needs:
        score += 3
        reasons.append("Rescue boat requested")

    # Vulnerable population
    if children > 0:
        score += 2
        reasons.append("Children affected")

    if elderly > 0:
        score += 2
        reasons.append("Elderly people affected")

    # Number of affected people
    if people_affected >= 20:
        score += 3
        reasons.append("Large number of people affected")
    elif people_affected >= 10:
        score += 2
        reasons.append("Multiple people affected")

    # Assign priority
    if score >= 8:
        priority = "Critical"
    elif score >= 5:
        priority = "High"
    elif score >= 3:
        priority = "Medium"
    else:
        priority = "Low"

    return {
        "priority": priority,
        "score": score,
        "reasons": reasons,
        "requires_human_review": True
    }
