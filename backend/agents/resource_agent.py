"""
AI Resource Recommendation Agent (Demonstration Decision Support).

Matches incident urgency, affected population, and requested needs against
DB-backed inventory across all 8 disaster-response resource categories.
All recommendations require explicit human approval before allocation.
"""

from backend.database.db import list_resources

# Map citizen-facing needs to canonical resource categories.
NEED_CATEGORY_RULES = [
    ("Rescue boat", "Rescue Boats"),
    ("Rescue team", "Rescue Teams"),
    ("Ambulance", "Ambulances"),
    ("Medical assistance", "Medical Teams"),
    ("Food", "Food Supplies"),
    ("Drinking water", "Drinking Water"),
    ("Shelter", "Temporary Shelters"),
    ("Evacuation", "Rescue Teams"),
]


def _compute_requested_items(incident: dict, assessment: dict) -> list[tuple[str, int, str]]:
    """Return list of (category, requested_quantity, rationale)."""
    needs = {str(n).strip().lower() for n in (incident.get("needs") or [])}
    priority = str(assessment.get("priority", "Low"))
    people = max(1, int(incident.get("people_affected", 1) or 1))
    injured = max(0, int(incident.get("people_injured", 0) or 0))
    emergency_type = str(incident.get("emergency_type", "")).lower()

    items: dict[str, tuple[int, str]] = {}

    def add_req(category: str, qty: int, reason: str) -> None:
        qty = max(1, int(qty))
        if category in items:
            prev_qty, prev_reason = items[category]
            if qty > prev_qty:
                items[category] = (qty, f"{prev_reason}; {reason}")
        else:
            items[category] = (qty, reason)

    if "rescue boat" in needs:
        boat_qty = max(1, (people + 9) // 10)
        add_req("Rescue Boats", boat_qty, f"Rescue boat requested for {people} affected person(s)")

    if "rescue team" in needs or "evacuation" in needs or "trapped" in emergency_type:
        team_qty = 2 if priority == "Critical" and people >= 15 else 1
        add_req("Rescue Teams", team_qty, "Rescue/evacuation support required")

    if "ambulance" in needs or injured >= 2:
        amb_qty = max(1, (injured + 2) // 3) if injured > 0 else 1
        add_req("Ambulances", amb_qty, f"Injured/emergency transport need ({injured} injured)")

    if "medical assistance" in needs or injured > 0 or "medical" in emergency_type:
        med_qty = 2 if injured >= 5 else 1
        add_req("Medical Teams", med_qty, "Medical assistance indicated in report")

    if "food" in needs:
        # 1 food package per 5 affected people (minimum 1)
        food_qty = max(1, (people + 4) // 5)
        add_req("Food Supplies", food_qty, f"Food packs scaled to {people} affected person(s)")

    if "drinking water" in needs:
        # 1 clean water kit per 4 affected people (minimum 1)
        water_qty = max(1, (people + 3) // 4)
        add_req("Drinking Water", water_qty, f"Drinking water scaled to {people} affected person(s)")

    if "shelter" in needs or "infrastructure" in emergency_type:
        shelter_qty = max(1, (people + 5) // 6)
        add_req("Temporary Shelters", shelter_qty, f"Temporary shelter capacity for {people} person(s)")

    if priority == "Critical":
        add_req("Emergency Equipment", 2, "Critical priority incident — standard emergency gear kit")
    elif priority == "High" and not items:
        add_req("Emergency Equipment", 1, "High priority assessment — baseline emergency equipment")

    return [(cat, qty, reason) for cat, (qty, reason) in items.items()]


def recommend_resources(
    incident: dict,
    assessment: dict,
    inventory: list[dict] | None = None,
) -> dict:
    """
    Generate structured recommendations with shortage analysis.
    Uses live SQLite inventory by default (clearly tagged Simulated vs Verified).
    """
    if inventory is None:
        inventory = list_resources()

    district = str(incident.get("district", "")).strip()
    district_lower = district.lower()
    priority = str(assessment.get("priority", "Low"))
    requested_items = _compute_requested_items(incident, assessment)

    recommendations = []
    shortage_count = 0

    for category, requested_qty, rationale in requested_items:
        # Prefer exact district match with highest available units.
        district_matches = [
            item for item in inventory
            if item.get("category") == category
            and str(item.get("district", "")).strip().lower() == district_lower
            and item.get("availability_status") != "Maintenance"
        ]
        district_matches.sort(key=lambda r: int(r.get("available_quantity", 0)), reverse=True)
        selected = district_matches[0] if district_matches else None

        available = int(selected.get("available_quantity", 0)) if selected else 0
        recommended_qty = min(requested_qty, available)
        shortage_qty = max(0, requested_qty - available)
        if shortage_qty > 0:
            shortage_count += 1

        if recommended_qty == requested_qty:
            avail_status = "Available"
        elif recommended_qty > 0:
            avail_status = "Partially Available"
        else:
            avail_status = "Shortage / Unavailable"

        recommendations.append({
            "resource_id": selected.get("resource_id") if selected else None,
            "category": category,
            "resource": selected.get("name") if selected else f"{category} (Not stocked in {district})",
            "unit": selected.get("unit", "units") if selected else "units",
            "requested_quantity": requested_qty,
            "available_quantity": available,
            "recommended_quantity": recommended_qty,
            "shortage_quantity": shortage_qty,
            "availability_status": avail_status,
            "inventory_source": selected.get("inventory_source", "Simulated") if selected else "Simulated",
            "location": district or "Unspecified",
            "rationale": rationale,
            "approval_status": "Pending Approval",
        })

    return {
        "incident_id": incident.get("incident_id"),
        "priority": priority,
        "recommendations": recommendations,
        "shortage_count": shortage_count,
        "requires_human_approval": True,
        "inventory_type": "Mixed (check per-item inventory_source: Simulated vs Verified)",
        "dispatch_status": "Not dispatched (demonstration system)",
    }
