"""
Optional Groq LLM Narrative Summary Service.

Generates concise natural-language coordinator briefs using Groq's REST API
when GROQ_API_KEY is configured. Gracefully falls back to a deterministic
template when no key is set or the external API is unavailable.

SAFETY GUARANTEE: LLM output is strictly advisory narrative text and can
NEVER override deterministic triage scores, priorities, or approval gates.
"""

import requests

from backend.core.config import get_groq_api_key, get_groq_model

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"


def is_groq_configured() -> bool:
    return bool(get_groq_api_key())


def _deterministic_summary(
    incident: dict,
    intake: dict,
    triage: dict,
    cluster_info: dict | None,
    resource_summary: dict | None,
) -> str:
    inc_id = incident.get("incident_id", "N/A")
    priority = triage.get("priority", "Unassessed")
    score = triage.get("score", "N/A")
    location = intake.get("normalized_location") or f"{incident.get('district', '')}, {incident.get('province', '')}"
    people = intake.get("people_affected", incident.get("people_affected", 0))
    vuln = intake.get("vulnerable_population", {})
    reasons = "; ".join(triage.get("reasons", [])) or "Standard triage criteria"

    parts = [
        f"Incident {inc_id} ({location}) is assessed as **{priority}** priority "
        f"(deterministic score: {score}) affecting {people} person(s) "
        f"({vuln.get('children', 0)} children, {vuln.get('elderly', 0)} elderly, {vuln.get('injured', 0)} injured). "
        f"Key triggers: {reasons}."
    ]

    if cluster_info and cluster_info.get("target_cluster"):
        tc = cluster_info["target_cluster"]
        parts.append(
            f"Geographic clustering flagged {tc['incident_count']} potentially related report(s) "
            f"in {tc['district']} ({tc['cluster_id']}); review required before any consolidation."
        )

    if resource_summary:
        rec_count = len(resource_summary.get("recommendations", []))
        shortages = resource_summary.get("shortage_count", 0)
        parts.append(
            f"Resource Agent queued {rec_count} simulated recommendation(s) "
            f"with {shortages} shortage flag(s). Mandatory human approval is required before allocation."
        )

    return " ".join(parts)


def generate_executive_summary(
    incident: dict,
    intake: dict,
    triage: dict,
    cluster_info: dict | None = None,
    resource_summary: dict | None = None,
) -> dict:
    fallback_text = _deterministic_summary(incident, intake, triage, cluster_info, resource_summary)
    api_key = get_groq_api_key()
    model = get_groq_model()

    if not api_key:
        return {
            "provider": "deterministic_fallback",
            "model": None,
            "summary": fallback_text,
            "llm_used": False,
            "can_override_safety_rules": False,
            "note": "GROQ_API_KEY not configured; generated deterministic coordinator brief.",
        }

    # Build sanitized operational context (no credentials, no tracking tokens, no contact info).
    context = {
        "incident_id": incident.get("incident_id"),
        "location": intake.get("normalized_location"),
        "emergency_type": incident.get("emergency_type"),
        "people_affected": intake.get("people_affected"),
        "vulnerable": intake.get("vulnerable_population"),
        "needs": intake.get("requested_needs"),
        "risk_keywords": intake.get("detected_risk_keywords"),
        "deterministic_priority": triage.get("priority"),
        "deterministic_score": triage.get("score"),
        "triage_reasons": triage.get("reasons"),
        "cluster_count": (cluster_info or {}).get("target_cluster", {}).get("incident_count") if (cluster_info or {}).get("target_cluster") else 1,
        "recommended_items": len((resource_summary or {}).get("recommendations", [])),
        "shortage_count": (resource_summary or {}).get("shortage_count", 0),
    }

    system_prompt = (
        "You are an advisory disaster-response briefing assistant inside FloodShield AI "
        "(a demonstration decision-support platform). Write a clear, concise 3-4 sentence "
        "executive summary for an authorized human coordinator. Never claim that real-world "
        "rescue teams have been dispatched. Never suggest changing or overriding the "
        "deterministic priority provided. Always note that human approval is required."
    )

    try:
        resp = requests.post(
            GROQ_CHAT_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"Summarize this incident coordination snapshot:\n{context}"},
                ],
                "temperature": 0.2,
                "max_tokens": 220,
            },
            timeout=15,
        )
        if resp.status_code != 200:
            return {
                "provider": "deterministic_fallback",
                "model": model,
                "summary": fallback_text,
                "llm_used": False,
                "can_override_safety_rules": False,
                "note": f"Groq API returned HTTP {resp.status_code}; fell back to deterministic summary.",
            }
        data = resp.json()
        text = data["choices"][0]["message"]["content"].strip()
        if not text:
            raise ValueError("Empty response content")
        return {
            "provider": "groq",
            "model": model,
            "summary": text,
            "llm_used": True,
            "can_override_safety_rules": False,
            "note": "Advisory Groq summary only — deterministic triage rules remain authoritative.",
        }
    except (requests.RequestException, KeyError, IndexError, ValueError):
        return {
            "provider": "deterministic_fallback",
            "model": model,
            "summary": fallback_text,
            "llm_used": False,
            "can_override_safety_rules": False,
            "note": "Groq service unreachable; fell back safely to deterministic coordinator brief.",
        }
