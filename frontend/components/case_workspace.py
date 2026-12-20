"""
Unified, step-by-step Case Workspace for FloodShield AI Admin Portal.

Replaces jumping across 4 separate pages (Incidents, AI Coordination, Resources,
Verification) with ONE clean screen per emergency report:
  Step 1: Assess Priority (runs Intake + Triage + Clustering + AI Summary)
  Step 2: Approve Aid (shows needed supplies + Approve/Reject right here)
  Step 3: Track Delivery & Close (4 checkboxes + remaining tasks)
"""

import html
from datetime import datetime

import pandas as pd
import streamlit as st

from frontend.services.api_client import (
    ApiClientError,
    add_internal_note,
    add_public_update,
    fetch_allocations,
    fetch_incident_clusters,
    fetch_incident_detail,
    fetch_incidents,
    review_allocation,
    run_ai_orchestration,
    run_replanning,
    submit_verification,
    update_incident_status,
)

PROVINCE_FILTERS = [
    "All",
    "Punjab",
    "Sindh",
    "Khyber Pakhtunkhwa",
    "Balochistan",
    "Gilgit Baltistan",
    "Azad Kashmir",
    "Islamabad",
]
PRIORITY_FILTERS = ["All", "Critical", "High", "Medium", "Low", "Unassessed"]


def _has_perm(user: dict, perm: str) -> bool:
    return perm in (user.get("permissions") or [])


def _priority_of(inc: dict) -> str:
    t = inc.get("triage")
    if isinstance(t, dict) and t.get("priority"):
        return str(t["priority"])
    return str(inc.get("priority") or "Unassessed")


def _badge(text: str, kind: str = "navy") -> str:
    return f'<span class="fs-pill fs-pill-{kind}">{html.escape(text)}</span>'


def _prio_kind(p: str) -> str:
    return {"Critical": "red", "High": "amber", "Medium": "teal", "Low": "green"}.get(p, "navy")


def _fmt_time(val: str | None) -> str:
    if not val:
        return "—"
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00")).strftime("%d %b, %I:%M %p")
    except ValueError:
        return str(val)


def render_cases_workspace(token: str, user: dict, all_incidents: list[dict], on_auth_expired) -> None:
    st.markdown("### Emergency Cases")
    st.caption("Pick a report below to assess priority, approve simulated aid, and track completion — all in one place.")

    # Simple 3-control filter bar
    f1, f2, f3 = st.columns([2.5, 1.2, 1.2])
    with f1:
        search = st.text_input("Search", placeholder="Search ID, name, district, or description...", key="cw_search", label_visibility="collapsed")
    with f2:
        prov = st.selectbox("Province", PROVINCE_FILTERS, key="cw_prov", label_visibility="collapsed")
    with f3:
        prio = st.selectbox("Priority", PRIORITY_FILTERS, key="cw_prio", label_visibility="collapsed")

    try:
        resp = fetch_incidents(token, search=search.strip() or None, province=prov, priority=prio)
        items = resp.get("incidents", [])
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    if not items:
        st.info("No reports match your filter.")
        return

    # Compact scannable list
    st.dataframe(
        pd.DataFrame([
            {
                "ID": i.get("incident_id"),
                "Location": f"{i.get('district', '')}, {i.get('province', '')}",
                "Type": i.get("emergency_type"),
                "People": int(i.get("people_affected", 0) or 0),
                "Injured": int(i.get("people_injured", 0) or 0),
                "Priority": _priority_of(i),
                "Status": i.get("status", "Received"),
            }
            for i in items
        ]),
        use_container_width=True,
        hide_index=True,
        height=min(260, 42 + 35 * len(items)),
    )

    selected_id = st.selectbox(
        "Open a Case",
        [i["incident_id"] for i in items],
        format_func=lambda iid: next(
            (f"{iid} — {x.get('district')}, {x.get('province')} ({x.get('emergency_type')} · {_priority_of(x)})" for x in items if x["incident_id"] == iid),
            iid,
        ),
        key="cw_selected_id",
    )

    try:
        detail = fetch_incident_detail(token, selected_id)
        allocs = fetch_allocations(token, incident_id=selected_id).get("allocations", [])
        cluster_resp = fetch_incident_clusters(token)
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    inc = detail["incident"]
    priority = detail.get("priority", _priority_of(inc))
    status_val = inc.get("status", "Received")
    triage = inc.get("triage") if isinstance(inc.get("triage"), dict) else None
    ver = inc.get("verification") if isinstance(inc.get("verification"), dict) else None
    replan = inc.get("replanning") if isinstance(inc.get("replanning"), dict) else None
    ai_summary = inc.get("ai_summary") if isinstance(inc.get("ai_summary"), dict) else None

    # Find if this case belongs to a nearby cluster
    related_cluster = next(
        (c for c in cluster_resp.get("clusters", []) if selected_id in c.get("incident_ids", [])),
        None,
    )

    # Clean single Case Header card
    needs_txt = ", ".join(inc.get("needs", [])) or "Not specified"
    contact_txt = inc.get("contact_info") or "No phone given"
    st.markdown(
        f"""
        <div class="fs-card" style="border-top:3px solid #0B1F3A;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <h3 style="margin:0; font-size:1.18rem;">{html.escape(selected_id)} — {html.escape(str(inc.get('emergency_type', '')))}</h3>
                <div>{_badge(priority, _prio_kind(priority))} &nbsp; {_badge(status_val, 'green' if status_val == 'Resolved' else 'teal')}</div>
            </div>
            <p style="margin-top:0.4rem; color:#0F172A;">
                <strong>{html.escape(str(inc.get('location', '')))}</strong>, {html.escape(str(inc.get('district', '')))}, {html.escape(str(inc.get('province', '')))}
            </p>
            <p style="margin-top:0.35rem; color:#334155;">{html.escape(str(inc.get('description', '')))}</p>
            <p style="margin-top:0.4rem; font-size:0.84rem; color:#64748B;">
                Reporter: {html.escape(str(inc.get('reporter_name', '')))} ({html.escape(contact_txt)}) ·
                People: {int(inc.get('people_affected', 0) or 0)} (Children: {int(inc.get('children', 0) or 0)}, Elderly: {int(inc.get('elderly', 0) or 0)}, Injured: {int(inc.get('people_injured', 0) or 0)}) ·
                Needs: {html.escape(needs_txt)}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if related_cluster:
        others = [x for x in related_cluster["incident_ids"] if x != selected_id]
        st.warning(
            f"**Possible related reports in {related_cluster['district']}:** {', '.join(others[:6])} "
            "(kept separate for your review — never merged automatically)."
        )

    # ================================================================
    # STEP 1: ASSESS PRIORITY & RUN AI
    # ================================================================
    with st.container(border=True):
        h1, h2 = st.columns([3.2, 1.4])
        with h1:
            st.markdown("#### Step 1 · Assess Priority")
            if triage:
                reasons = ", ".join(triage.get("reasons", [])) or "Standard rules"
                st.markdown(f"Assessed as **{triage.get('priority')}** (Score {triage.get('score')}) — {reasons}.")
            else:
                st.caption("Not assessed yet. Click the button to score urgency, check nearby reports, and queue suggested supplies.")
        with h2:
            if _has_perm(user, "run_triage"):
                label = "Re-run Assessment" if triage else "Run AI Assessment"
                if st.button(label, type="primary", use_container_width=True, key=f"cw_run_{selected_id}"):
                    try:
                        with st.spinner("Assessing report and suggesting supplies..."):
                            run_ai_orchestration(token, selected_id, include_llm_summary=True)
                        st.success("Assessment complete! Check Step 2 below.")
                        st.rerun()
                    except ApiClientError as exc:
                        if exc.status_code == 401:
                            on_auth_expired()
                            return
                        st.error(exc.message)

        if ai_summary and ai_summary.get("summary"):
            tag = "AI Brief (Groq)" if ai_summary.get("llm_used") else "Auto Brief"
            st.info(f"**{tag}:** {ai_summary['summary']}")

    # ================================================================
    # STEP 2: APPROVE AID (SIMULATED)
    # ================================================================
    with st.container(border=True):
        st.markdown("#### Step 2 · Approve Suggested Aid")
        if not allocs:
            st.caption("No aid suggestions yet. Click **Run AI Assessment** in Step 1 above.")
        else:
            st.caption("Demo inventory only — approving logs a simulated allocation, not real dispatch.")
            can_approve = _has_perm(user, "approve_resources")
            for a in allocs:
                shortage = int(a.get("shortage_quantity", 0))
                status_lbl = a["approval_status"]
                c_info, c_a, c_r = st.columns([3.4, 1.0, 0.8])
                with c_info:
                    shortage_txt = f" · ⚠️ Short by {shortage}" if shortage > 0 else ""
                    st.markdown(
                        f"**{a['resource_name']}** — Need **{a['requested_quantity']}**, "
                        f"Can send **{a['recommended_quantity']}**{shortage_txt} "
                        f"({_badge(status_lbl, 'green' if status_lbl == 'Approved' else 'red' if status_lbl == 'Rejected' else 'amber')})",
                        unsafe_allow_html=True,
                    )
                if status_lbl == "Pending Approval" and can_approve:
                    with c_a:
                        if st.button("Approve", type="primary", key=f"cw_app_{a['allocation_id']}", use_container_width=True):
                            try:
                                review_allocation(token, a["allocation_id"], "Approve", review_notes="Approved in Case View")
                                st.rerun()
                            except ApiClientError as exc:
                                st.error(exc.message)
                    with c_r:
                        if st.button("Reject", key=f"cw_rej_{a['allocation_id']}", use_container_width=True):
                            try:
                                review_allocation(token, a["allocation_id"], "Reject", review_notes="Rejected in Case View")
                                st.rerun()
                            except ApiClientError as exc:
                                st.error(exc.message)
            if any(a["approval_status"] == "Pending Approval" for a in allocs) and not can_approve:
                st.caption("Ask a Disaster Admin or Super Admin to approve pending items.")

    # ================================================================
    # STEP 3: TRACK COMPLETION & CLOSE
    # ================================================================
    with st.container(border=True):
        st.markdown("#### Step 3 · Track Completion")
        details = ver.get("verification_details", {}) if ver else {}
        if ver:
            st.progress(
                int(ver.get("progress_percent", 0)) / 100.0,
                text=f"{ver.get('completed_checks', 0)}/4 done — {ver.get('verification_status')}",
            )

        if _has_perm(user, "verify_response"):
            with st.form(f"cw_ver_{selected_id}"):
                v1, v2, v3, v4 = st.columns(4)
                with v1:
                    c_team = st.checkbox("Team arrived", value=bool(details.get("team_arrived")))
                with v2:
                    c_med = st.checkbox("Medical help", value=bool(details.get("medical_support_delivered")))
                with v3:
                    c_food = st.checkbox("Food delivered", value=bool(details.get("food_delivered")))
                with v4:
                    c_safe = st.checkbox("People safe", value=bool(details.get("people_accounted_for")))

                outstanding = st.text_input(
                    "Anything still needed? (optional)",
                    value=str(ver.get("outstanding_requirements") or "") if ver else "",
                    placeholder="e.g. Clean drinking water still needed",
                )
                save_ver = st.form_submit_button("Save Progress (Demo)", type="primary")

            if save_ver:
                try:
                    submit_verification(
                        token,
                        selected_id,
                        {
                            "team_arrived": c_team,
                            "medical_support_delivered": c_med,
                            "food_delivered": c_food,
                            "people_accounted_for": c_safe,
                            "outstanding_requirements": outstanding.strip() or None,
                            "is_simulated": True,
                        },
                    )
                    # Auto-refresh next steps right after saving progress!
                    if _has_perm(user, "run_replan"):
                        run_replanning(token, selected_id)
                    st.success("Progress saved.")
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)
        else:
            st.caption("Read-only access: you cannot edit completion checks.")

        if replan and replan.get("pending_tasks"):
            st.markdown("**Still to do:**")
            for task in replan["pending_tasks"]:
                st.write(f"• {task}")
        elif ver and ver.get("verification_status") == "Resolved":
            st.success("All 4 checks completed — this case is **Resolved** (demo).")

    # ================================================================
    # OPTIONAL DETAILS: NOTES, CITIZEN UPDATE, STATUS & HISTORY
    # ================================================================
    with st.expander("Notes, Citizen Updates & History"):
        n_priv, n_pub = st.columns(2, gap="medium")
        with n_priv:
            st.markdown("**Private Staff Note** *(hidden from citizen)*")
            if _has_perm(user, "add_internal_notes"):
                with st.form(f"cw_note_{selected_id}", clear_on_submit=True):
                    note_txt = st.text_area("Note", height=70, label_visibility="collapsed", placeholder="Add a private note for your team...")
                    if st.form_submit_button("Save Staff Note"):
                        if len(note_txt.strip()) >= 2:
                            try:
                                add_internal_note(token, selected_id, note_txt.strip())
                                st.rerun()
                            except ApiClientError as exc:
                                st.error(exc.message)
            for n in detail.get("internal_notes", [])[:5]:
                st.caption(f"**{n['author_username']}** ({_fmt_time(n['created_at'])}): {n['note']}")

        with n_pub:
            st.markdown("**Message to Citizen** *(visible on Track My Report)*")
            if _has_perm(user, "add_public_updates"):
                with st.form(f"cw_pub_{selected_id}", clear_on_submit=True):
                    pub_txt = st.text_area("Message", height=70, label_visibility="collapsed", placeholder="Write a reassuring update for the reporter...")
                    if st.form_submit_button("Send Update"):
                        if len(pub_txt.strip()) >= 3:
                            try:
                                add_public_update(token, selected_id, pub_txt.strip())
                                st.rerun()
                            except ApiClientError as exc:
                                st.error(exc.message)
            for u in reversed(detail.get("public_updates", [])[-5:]):
                st.caption(f"**{_fmt_time(u.get('created_at'))}**: {u.get('message')}")

        history = detail.get("history", [])
        if history:
            st.markdown("**Activity Timeline**")
            st.dataframe(
                pd.DataFrame([
                    {
                        "When": _fmt_time(h.get("created_at")),
                        "What": h.get("details") or h.get("action"),
                        "Who": h.get("actor_username"),
                    }
                    for h in history[:15]
                ]),
                use_container_width=True,
                hide_index=True,
            )

        if _has_perm(user, "update_incident_status"):
            st.caption("Tip: Use Step 3 above to complete all 4 checks before marking a case **Resolved**.")
            if st.button("Mark 'Under Assessment'", key=f"cw_ua_{selected_id}"):
                try:
                    update_incident_status(token, selected_id, "Under Assessment", "Opened by coordinator")
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)
