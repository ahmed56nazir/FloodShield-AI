"""
Incident Clustering Agent (Geographic Grouping for Human Review).

Identifies potentially related emergency reports from the same geographic area.
STRICT RULE: Never automatically merges incidents — always flags clusters for
human coordinator review.
"""

from collections import defaultdict


def _location_tokens(incident: dict) -> set[str]:
    raw = " ".join([
        str(incident.get("tehsil_village") or ""),
        str(incident.get("location") or ""),
    ]).lower()
    return {tok.strip(".,;:-()") for tok in raw.split() if len(tok.strip(".,;:-()")) >= 3}


def cluster_incidents(incidents: list[dict], target_incident_id: str | None = None) -> dict:
    """
    Group reports sharing the same (province, district).
    When target_incident_id is provided, highlights the cluster containing it.
    """
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for inc in incidents:
        prov = str(inc.get("province", "")).strip()
        dist = str(inc.get("district", "")).strip()
        if not prov or not dist:
            continue
        groups[(prov.lower(), dist.lower())].append(inc)

    clusters = []
    target_cluster = None

    for (prov_l, dist_l), members in sorted(groups.items(), key=lambda kv: len(kv[1]), reverse=True):
        if len(members) < 2:
            continue

        # Compute simple shared-location & shared-type signals.
        type_set = sorted({str(m.get("emergency_type", "Other")) for m in members})
        token_counts: dict[str, int] = defaultdict(int)
        for m in members:
            for tok in _location_tokens(m):
                token_counts[tok] += 1
        shared_terms = sorted([tok for tok, cnt in token_counts.items() if cnt >= 2])[:6]

        total_affected = sum(int(m.get("people_affected", 0) or 0) for m in members)
        total_injured = sum(int(m.get("people_injured", 0) or 0) for m in members)
        inc_ids = [m["incident_id"] for m in members if m.get("incident_id")]

        similarity_signals = [f"{len(members)} reports in {members[0].get('district')}, {members[0].get('province')}"]
        if len(type_set) == 1:
            similarity_signals.append(f"All share emergency type: {type_set[0]}")
        if shared_terms:
            similarity_signals.append(f"Shared location terms: {', '.join(shared_terms)}")

        cluster_obj = {
            "cluster_id": f"CLU-{dist_l[:4].upper()}-{len(clusters) + 1:02d}",
            "province": members[0].get("province"),
            "district": members[0].get("district"),
            "incident_count": len(members),
            "incident_ids": inc_ids,
            "emergency_types": type_set,
            "total_people_affected": total_affected,
            "total_people_injured": total_injured,
            "similarity_signals": similarity_signals,
            "auto_merged": False,
            "requires_human_review": True,
        }
        clusters.append(cluster_obj)

        if target_incident_id and target_incident_id in inc_ids:
            target_cluster = cluster_obj

    return {
        "agent": "Incident Clustering Agent",
        "total_clusters": len(clusters),
        "clusters": clusters,
        "target_cluster": target_cluster,
        "auto_merged": False,
        "requires_human_review": True,
        "note": "Clusters indicate potentially related reports only. Incidents are never merged automatically.",
    }
