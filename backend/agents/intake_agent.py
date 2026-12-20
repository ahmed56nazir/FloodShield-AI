"""
Intake Agent (Deterministic Validation & Report Structuring).

Validates required fields, normalizes locations, computes vulnerability
indicators, and extracts risk keywords from free-text descriptions without
modifying original citizen submissions.
"""

SAFETY_KEYWORDS = (
    "trapped",
    "drowning",
    "rising water",
    "roof",
    "collapse",
    "collapsed",
    "bleeding",
    "unconscious",
    "infant",
    "pregnant",
    "urgent",
    "stranded",
    "heart",
    "ambulance",
)


def process_intake(incident: dict) -> dict:
    issues: list[str] = []

    reporter_name = str(incident.get("reporter_name", "")).strip()
    province = str(incident.get("province", "")).strip()
    district = str(incident.get("district", "")).strip()
    location = str(incident.get("location", "")).strip()
    description = str(incident.get("description", "")).strip()

    people_affected = int(incident.get("people_affected", 0) or 0)
    children = int(incident.get("children", 0) or 0)
    elderly = int(incident.get("elderly", 0) or 0)
    injured = int(incident.get("people_injured", 0) or 0)

    if not reporter_name:
        issues.append("Reporter name is missing")
    if not province:
        issues.append("Province is missing")
    if not district:
        issues.append("District is missing")
    if not location:
        issues.append("Specific location is missing")
    if people_affected <= 0:
        issues.append("People affected must be greater than zero")
    if children + elderly > people_affected and people_affected > 0:
        issues.append("Children + elderly exceeds total people affected")
    if injured > people_affected and people_affected > 0:
        issues.append("Injured count exceeds total people affected")

    desc_lower = description.lower()
    detected_keywords = [kw for kw in SAFETY_KEYWORDS if kw in desc_lower]

    vulnerable_count = children + elderly + injured
    vulnerability_ratio = round(min(1.0, vulnerable_count / max(1, people_affected)), 2)

    return {
        "agent": "Intake Agent",
        "valid": len(issues) == 0,
        "validation_issues": issues,
        "normalized_location": ", ".join(
            p for p in [incident.get("tehsil_village"), location, district, province] if p
        ),
        "emergency_type": incident.get("emergency_type", "Other"),
        "people_affected": people_affected,
        "vulnerable_population": {
            "children": children,
            "elderly": elderly,
            "injured": injured,
            "vulnerability_ratio": vulnerability_ratio,
        },
        "requested_needs": list(incident.get("needs") or []),
        "detected_risk_keywords": detected_keywords,
        "deterministic": True,
    }
