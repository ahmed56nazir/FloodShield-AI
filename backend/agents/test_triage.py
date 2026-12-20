"""Standalone quick demo script for the FloodShield AI triage agent."""

from backend.agents.triage_agent import assess_incident

if __name__ == "__main__":
    demo_incident = {
        "people_affected": 12,
        "children": 3,
        "elderly": 2,
        "people_injured": 1,
        "emergency_type": "Trapped People",
        "needs": [
            "Rescue boat",
            "Medical assistance",
            "Food",
        ],
    }

    result = assess_incident(demo_incident)
    print("FloodShield AI - Triage Assessment")
    print("----------------------------------")
    print(result)
