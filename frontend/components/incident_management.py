import html
from datetime import datetime

import pandas as pd
import streamlit as st

from frontend.services.api_client import (
    ApiClientError,
    add_internal_note,
    add_public_update,
    fetch_incident_detail,
    fetch_incidents,
    run_incident_triage,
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

EMERGENCY_TYPE_FILTERS = [
    "All",
    "Flood",
    "Trapped People",
    "Medical Emergency",
    "Infrastructure Damage",
    "Other",
]

WORKFLOW_STATUSES = [
    "Received",
    "Under Assessment",
    "Prioritized",
    "Awaiting Approval",
    "Response Initiated",
    "Partially Completed",
    "Resolved",
]

STATUS_PROGRESS = {
    "Received": 15,
    "Under Assessment": 30,
    "Prioritized": 45,
    "Awaiting Approval": 60,
    "Response Initiated": 75,
    "Partially Completed": 85,
    "Resolved": 100,
    "Pending": 40,
}


def _fmt_time(value: str | None) -> str:
    if not value:
        return "Legacy record (no timestamp)"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y, %I:%M %p UTC")
    except ValueError:
        return str(value)


def _has_perm(user: dict, permission: str) -> bool:
    return permission in (user.get("permissions") or [])


def _priority_of(incident: dict) -> str:
    triage = incident.get("triage")
    if isinstance(triage, dict) and triage.get("priority"):
        return str(triage["priority"])
    if incident.get("priority"):
        return str(incident["priority"])
    return "Unassessed"


def _pill_html(text: str, kind: str = "navy") -> str:
    return f'<span class="fs-pill fs-pill-{kind}">{html.escape(text)}</span>'


def _priority_tone(priority: str) -> str:
    return {
        "Critical": "red",
        "High": "amber",
        "Medium": "teal",
        "Low": "green",
    }.get(priority, "navy")


def _status_tone(status_text: str) -> str:
    if status_text == "Resolved":
        return "green"
    if status_text in {"Partially Completed", "Response Initiated"}:
        return "teal"
    if status_text in {"Awaiting Approval", "Pending"}:
        return "amber"
    return "navy"


def render_incident_management(token: str, user: dict, all_incidents: list[dict], on_auth_expired) -> None:
    st.markdown("### Incident Management")
    st.caption(
        "Search, filter, triage, manage workflow statuses, publish citizen-facing updates, "
        "record confidential internal notes, and review full incident audit history."
    )

    # ------------------------------------------------------------------
    # SEARCH & MULTI-FIELD FILTERS
    # ------------------------------------------------------------------
    districts = sorted({str(i.get("district", "")).strip() for i in all_incidents if i.get("district")})
    with st.container(border=True):
        f_top_l, f_top_r = st.columns([3.5, 1.5])
        with f_top_l:
            search_text = st.text_input(
                "Search Incidents",
                placeholder="Search by Incident ID, reporter, location, district, or description...",
                key="inc_mgmt_search",
            )
        with f_top_r:
            st.markdown("<div style='height: 1.75rem;'></div>", unsafe_allow_html=True)
            if st.button("Reset Filters", use_container_width=True, key="inc_mgmt_reset"):
                for k in ("inc_mgmt_search", "inc_mgmt_prov", "inc_mgmt_dist", "inc_mgmt_prio", "inc_mgmt_type", "inc_mgmt_status"):
                    if k in st.session_state:
                        del st.session_state[k]
                st.rerun()

        c1, c2, c3, c4, c5 = st.columns(5)
        with c1:
            province_filter = st.selectbox("Province", PROVINCE_FILTERS, key="inc_mgmt_prov")
        with c2:
            district_filter = st.selectbox("District", ["All"] + districts, key="inc_mgmt_dist")
        with c3:
            priority_filter = st.selectbox("Priority", PRIORITY_FILTERS, key="inc_mgmt_prio")
        with c4:
            type_filter = st.selectbox("Emergency Type", EMERGENCY_TYPE_FILTERS, key="inc_mgmt_type")
        with c5:
            status_filter = st.selectbox("Workflow Status", ["All"] + WORKFLOW_STATUSES + ["Pending"], key="inc_mgmt_status")

    try:
        filtered_resp = fetch_incidents(
            token,
            search=search_text.strip() or None,
            province=province_filter,
            district=district_filter,
            priority=priority_filter,
            emergency_type=type_filter,
            status=status_filter,
        )
        filtered = filtered_resp.get("incidents", [])
        total_count = filtered_resp.get("total_incidents", len(all_incidents))
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    st.caption(f"Showing **{len(filtered)}** of **{total_count}** emergency report(s).")

    if not filtered:
        st.info("No incidents match the current search or filter criteria.")
        return

    # ------------------------------------------------------------------
    # INCIDENTS TABLE
    # ------------------------------------------------------------------
    table_rows = [
        {
            "Incident ID": i.get("incident_id", "N/A"),
            "Province": i.get("province", "N/A"),
            "District": i.get("district", "N/A"),
            "Location": i.get("location", "N/A"),
            "Type": i.get("emergency_type", "N/A"),
            "Affected": int(i.get("people_affected", 0) or 0),
            "Injured": int(i.get("people_injured", 0) or 0),
            "Priority": _priority_of(i),
            "Status": i.get("status", "Received"),
        }
        for i in filtered
    ]
    st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------
    # INDIVIDUAL INCIDENT DETAIL WORKSPACE
    # ------------------------------------------------------------------
    st.divider()
    filtered_ids = [i["incident_id"] for i in filtered if i.get("incident_id")]
    selected_id = st.selectbox(
        "Inspect & Manage Incident",
        filtered_ids,
        format_func=lambda iid: next(
            (
                f"{iid} — {item.get('district', '')}, {item.get('province', '')} "
                f"({_priority_of(item)} | {item.get('status', 'Received')})"
                for item in filtered
                if item.get("incident_id") == iid
            ),
            iid,
        ),
        key="inc_mgmt_selected_id",
    )

    try:
        detail = fetch_incident_detail(token, selected_id)
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    inc = detail["incident"]
    priority = detail.get("priority", _priority_of(inc))
    status_val = inc.get("status", "Received")
    internal_notes = detail.get("internal_notes", [])
    public_updates = detail.get("public_updates", [])
    history = detail.get("history", [])

    # Header Summary Card
    loc_parts = [inc.get("tehsil_village"), inc.get("location"), inc.get("district"), inc.get("province")]
    loc_display = html.escape(", ".join(p for p in loc_parts if p))
    needs_display = html.escape(", ".join(inc.get("needs", [])) or "None specified")
    contact_display = html.escape(inc.get("contact_info") or "Not provided")

    st.markdown(
        f"""
        <div class="fs-card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <h3 style="font-size:1.25rem; margin:0;">{html.escape(selected_id)} — {html.escape(str(inc.get('emergency_type', 'Emergency')))}</h3>
                <div>
                    {_pill_html(f"Priority: {priority}", _priority_tone(priority))}
                    &nbsp;
                    {_pill_html(f"Status: {status_val}", _status_tone(status_val))}
                </div>
            </div>
            <p style="margin-top:0.5rem; color:#334155;">
                <strong>Location:</strong> {loc_display}<br/>
                <strong>Reporter:</strong> {html.escape(str(inc.get('reporter_name', 'N/A')))} &nbsp;|&nbsp;
                <strong>Contact:</strong> {contact_display} &nbsp;|&nbsp;
                <strong>Submitted:</strong> {html.escape(_fmt_time(inc.get('created_at')))}
            </p>
            <p style="margin-top:0.45rem; color:#1E293B;">
                <strong>Description:</strong> {html.escape(str(inc.get('description', 'N/A')))}
            </p>
            <p style="margin-top:0.4rem; color:#475569; font-size:0.88rem;">
                <strong>People Affected:</strong> {int(inc.get('people_affected', 0) or 0)} &nbsp;|&nbsp;
                <strong>Children:</strong> {int(inc.get('children', 0) or 0)} &nbsp;|&nbsp;
                <strong>Elderly:</strong> {int(inc.get('elderly', 0) or 0)} &nbsp;|&nbsp;
                <strong>Injured:</strong> {int(inc.get('people_injured', 0) or 0)} &nbsp;|&nbsp;
                <strong>Requested Assistance:</strong> {needs_display}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_triage, tab_status, tab_notes, tab_history = st.tabs([
        "AI Triage",
        "Status & Progress",
        "Notes & Public Updates",
        "Incident History",
    ])

    # ---------------- TAB 1: AI TRIAGE ----------------
    with tab_triage:
        triage = inc.get("triage")
        if isinstance(triage, dict):
            tc1, tc2, tc3 = st.columns(3)
            tc1.metric("Assessed Priority", triage.get("priority", "N/A"))
            tc2.metric("Triage Score", triage.get("score", "N/A"))
            tc3.metric("Human Review Required", "Yes" if triage.get("requires_human_review", True) else "No")
            st.markdown("**Transparent Assessment Criteria:**")
            for reason in triage.get("reasons", []):
                st.write(f"• {reason}")
        else:
            st.info("AI triage has not been executed for this incident yet.")

        if _has_perm(user, "run_triage"):
            btn_label = "Re-run AI Triage" if isinstance(triage, dict) else "Run AI Triage"
            if st.button(btn_label, type="primary", key=f"triage_btn_{selected_id}"):
                try:
                    with st.spinner("Assessing incident urgency..."):
                        run_incident_triage(token, selected_id)
                    st.success(f"AI triage completed for {selected_id}.")
                    st.rerun()
                except ApiClientError as exc:
                    if exc.status_code == 401:
                        on_auth_expired()
                        return
                    st.error(exc.message)
        else:
            st.caption("Your role does not have permission to run AI triage.")

    # ---------------- TAB 2: STATUS & PROGRESS ----------------
    with tab_status:
        progress_pct = STATUS_PROGRESS.get(status_val, 20)
        st.progress(progress_pct / 100.0, text=f"Current Workflow Progress: {status_val} ({progress_pct}%)")

        ver = inc.get("verification")
        verified_resolved = isinstance(ver, dict) and ver.get("verification_status") == "Resolved"

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Triage", "Done" if isinstance(inc.get("triage"), dict) else "Pending")
        m2.metric("Resources", "Recommended" if isinstance(inc.get("resource_recommendations"), dict) else "Pending")
        m3.metric("Verification", ver.get("verification_status", "Pending") if isinstance(ver, dict) else "Not Started")
        m4.metric("Replanning", "Reviewed" if isinstance(inc.get("replanning"), dict) else "Pending")

        if _has_perm(user, "update_incident_status"):
            st.markdown("#### Update Workflow Status")
            if not verified_resolved:
                st.info(
                    "Governance Rule: **Resolved** cannot be set until all 4 verification checks "
                    "are completed in the Verification module."
                )
            default_idx = WORKFLOW_STATUSES.index(status_val) if status_val in WORKFLOW_STATUSES else 0
            with st.form(f"status_form_{selected_id}"):
                new_status = st.selectbox("New Status", WORKFLOW_STATUSES, index=default_idx)
                reason = st.text_input(
                    "Change Reason / Summary (logged in audit history)",
                    placeholder="e.g. Initial coordinator assessment completed.",
                )
                save_status = st.form_submit_button("Update Status", type="primary")

            if save_status:
                try:
                    update_incident_status(token, selected_id, new_status, reason.strip() or None)
                    st.success(f"Status updated to **{new_status}**.")
                    st.rerun()
                except ApiClientError as exc:
                    if exc.status_code == 401:
                        on_auth_expired()
                        return
                    st.error(exc.message)
        else:
            st.caption("Your role has read-only access and cannot change incident statuses.")

    # ---------------- TAB 3: INTERNAL NOTES & PUBLIC UPDATES ----------------
    with tab_notes:
        col_priv, col_pub = st.columns(2, gap="medium")

        with col_priv:
            st.markdown(f"**Internal Staff Notes** &nbsp; {_pill_html('Staff Only', 'red')}", unsafe_allow_html=True)
            st.caption("Confidential — NEVER visible on the citizen tracking portal.")
            if _has_perm(user, "add_internal_notes"):
                with st.form(f"note_form_{selected_id}", clear_on_submit=True):
                    note_text = st.text_area("Add internal note", height=85, placeholder="Enter coordinator note...")
                    if st.form_submit_button("Save Internal Note", use_container_width=True):
                        if len(note_text.strip()) < 2:
                            st.error("Please enter at least 2 characters.")
                        else:
                            try:
                                add_internal_note(token, selected_id, note_text.strip())
                                st.success("Internal note saved.")
                                st.rerun()
                            except ApiClientError as exc:
                                if exc.status_code == 401:
                                    on_auth_expired()
                                    return
                                st.error(exc.message)

            if internal_notes:
                for n in internal_notes:
                    st.markdown(
                        f"""
                        <div class="fs-card" style="padding:0.75rem 1rem; margin-bottom:0.5rem; border-left:3px solid #B91C1C;">
                            <div style="font-size:0.78rem; color:#64748B;">
                                <strong>{html.escape(n['author_username'])}</strong> ({html.escape(n['author_role'])}) · {html.escape(_fmt_time(n['created_at']))}
                            </div>
                            <p style="margin-top:0.3rem; color:#1E293B;">{html.escape(n['note'])}</p>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No internal notes recorded yet.")

        with col_pub:
            st.markdown(f"**Public Citizen Updates** &nbsp; {_pill_html('Citizen Visible', 'teal')}", unsafe_allow_html=True)
            st.caption("Shown on Track My Report to the citizen holding the valid tracking token.")
            if _has_perm(user, "add_public_updates"):
                with st.form(f"pub_upd_form_{selected_id}", clear_on_submit=True):
                    pub_msg = st.text_area(
                        "Publish citizen-safe update",
                        height=85,
                        placeholder="e.g. Your report has been reviewed by a coordinator (demo).",
                    )
                    if st.form_submit_button("Publish Public Update", type="primary", use_container_width=True):
                        if len(pub_msg.strip()) < 3:
                            st.error("Please enter at least 3 characters.")
                        else:
                            try:
                                add_public_update(token, selected_id, pub_msg.strip())
                                st.success("Public update published.")
                                st.rerun()
                            except ApiClientError as exc:
                                if exc.status_code == 401:
                                    on_auth_expired()
                                    return
                                st.error(exc.message)

            if public_updates:
                for u in reversed(public_updates):
                    st.markdown(
                        f"""
                        <div class="fs-card" style="padding:0.75rem 1rem; margin-bottom:0.5rem; border-left:3px solid #0D7377;">
                            <div style="font-size:0.78rem; color:#64748B;">
                                <strong style="color:#0D7377;">{html.escape(str(u.get('status_snapshot') or 'Update'))}</strong> · {html.escape(_fmt_time(u.get('created_at')))}
                            </div>
                            <p style="margin-top:0.3rem; color:#1E293B;">{html.escape(str(u.get('message', '')))}</p>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No public updates published yet.")

    # ---------------- TAB 4: INCIDENT HISTORY ----------------
    with tab_history:
        if history:
            st.dataframe(
                pd.DataFrame([
                    {
                        "Timestamp": _fmt_time(h.get("created_at")),
                        "Action": h.get("action", ""),
                        "From → To": f"{h.get('from_status') or '—'} → {h.get('to_status') or '—'}",
                        "Actor": f"{h.get('actor_username', '')} ({h.get('actor_role', '')})",
                        "Details": h.get("details") or "",
                    }
                    for h in history
                ]),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info(
                "No recorded history entries yet (legacy incidents created before Phase 2 "
                "begin logging history from their first new action)."
            )
