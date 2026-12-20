import html

import pandas as pd
import streamlit as st

from frontend.components.styles import render_kpi_card
from frontend.services.api_client import (
    ApiClientError,
    fetch_verifications,
    run_replanning,
    submit_verification,
)


def _has_perm(user: dict, permission: str) -> bool:
    return permission in (user.get("permissions") or [])


def _ver_status(incident: dict) -> str:
    ver = incident.get("verification")
    if isinstance(ver, dict) and ver.get("verification_status"):
        return str(ver["verification_status"])
    return "Unverified"


def render_verification_replanning(token: str, user: dict, incidents: list[dict], on_auth_expired) -> None:
    st.markdown("### Verification & Replanning")
    st.caption(
        "Record response completion milestones, evaluate verification status, and run the "
        "Replanning Agent to identify pending tasks and recommended next actions."
    )

    st.markdown(
        """
        <div class="fs-disclaimer" style="margin-top:0.25rem; margin-bottom:1rem;">
            <strong>Demonstration Notice:</strong> Verification and delivery records marked
            <strong>Simulated</strong> are for demonstration purposes only and do not confirm
            real-world rescue arrivals or supply deliveries.
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not incidents:
        st.info("No incidents are available to verify yet.")
        return

    resolved_cnt = sum(1 for i in incidents if _ver_status(i) == "Resolved")
    partial_cnt = sum(1 for i in incidents if _ver_status(i) == "Partially Completed")
    pending_cnt = len(incidents) - resolved_cnt - partial_cnt
    replan_cnt = sum(
        1 for i in incidents
        if isinstance(i.get("verification"), dict) and i["verification"].get("requires_replanning")
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Resolved", resolved_cnt, tone="green")
    with k2:
        render_kpi_card("Partially Completed", partial_cnt, tone="teal")
    with k3:
        render_kpi_card("Pending / Unverified", pending_cnt, tone="high")
    with k4:
        render_kpi_card("Replanning Needed", replan_cnt, tone="critical")

    st.markdown("<div style='height:0.75rem;'></div>", unsafe_allow_html=True)

    selected_id = st.selectbox(
        "Select Incident",
        [i["incident_id"] for i in incidents if i.get("incident_id")],
        format_func=lambda iid: next(
            (
                f"{iid} — {i.get('district')}, {i.get('province')} "
                f"(Verification: {_ver_status(i)})"
                for i in incidents
                if i["incident_id"] == iid
            ),
            iid,
        ),
        key="ver_selected_inc",
    )

    inc = next(i for i in incidents if i["incident_id"] == selected_id)
    ver = inc.get("verification") if isinstance(inc.get("verification"), dict) else None
    details = ver.get("verification_details", {}) if ver else {}
    replan = inc.get("replanning") if isinstance(inc.get("replanning"), dict) else None

    col_form, col_eval = st.columns([1.05, 1.15], gap="medium")

    with col_form:
        st.markdown("#### Record Verification Checklist")
        if _has_perm(user, "verify_response"):
            with st.form(f"verify_form_{selected_id}"):
                team_arrived = st.checkbox("Rescue team arrived", value=bool(details.get("team_arrived", False)))
                medical_delivered = st.checkbox("Medical assistance delivered", value=bool(details.get("medical_support_delivered", False)))
                food_delivered = st.checkbox("Food delivered", value=bool(details.get("food_delivered", False)))
                people_accounted = st.checkbox("People accounted for", value=bool(details.get("people_accounted_for", False)))
                outstanding = st.text_area(
                    "Outstanding Assistance Requirements",
                    value=str(ver.get("outstanding_requirements") or "") if ver else "",
                    placeholder="e.g. Clean drinking water still required for 2 families.",
                    height=80,
                )
                notes = st.text_input("Coordinator Notes (Optional)", placeholder="Brief verification remark...")
                is_simulated = st.checkbox(
                    "Label as Simulated Demonstration Record",
                    value=bool(ver.get("is_simulated", True)) if ver else True,
                )
                submit_btn = st.form_submit_button("Run Verification Agent", type="primary", use_container_width=True)

            if submit_btn:
                try:
                    with st.spinner("Evaluating verification milestones..."):
                        res = submit_verification(
                            token,
                            selected_id,
                            {
                                "team_arrived": team_arrived,
                                "medical_support_delivered": medical_delivered,
                                "food_delivered": food_delivered,
                                "people_accounted_for": people_accounted,
                                "outstanding_requirements": outstanding.strip() or None,
                                "notes": notes.strip() or None,
                                "is_simulated": is_simulated,
                            },
                        )
                    st.success(f"Verification recorded: **{res.get('incident_status')}**.")
                    st.rerun()
                except ApiClientError as exc:
                    if exc.status_code == 401:
                        on_auth_expired()
                        return
                    st.error(exc.message)
        else:
            st.info("Your role has read-only access and cannot record verification updates.")

    with col_eval:
        st.markdown("#### Verification Progress")
        if ver:
            v_status = ver.get("verification_status", "Pending")
            completed = int(ver.get("completed_checks", 0))
            total = int(ver.get("total_checks", 4))
            pct = int(round((completed / total) * 100)) if total else 0
            badge_kind = "green" if v_status == "Resolved" else "teal" if v_status == "Partially Completed" else "amber"
            sim_badge = (
                '<span class="fs-pill fs-pill-amber">Simulated</span>'
                if ver.get("is_simulated", True)
                else '<span class="fs-pill fs-pill-teal">Coordinator Record</span>'
            )
            st.markdown(
                f'<span class="fs-pill fs-pill-{badge_kind}">{html.escape(v_status)}</span> &nbsp; {sim_badge}',
                unsafe_allow_html=True,
            )
            st.progress(pct / 100.0, text=f"{completed} of {total} checks completed ({pct}%)")

            comp_tasks = ver.get("completed_tasks") or [
                k.replace("_", " ").title() for k, v in details.items() if v
            ]
            pend_tasks = ver.get("pending_tasks") or [
                k.replace("_", " ").title() for k, v in details.items() if not v
            ]

            t_l, t_r = st.columns(2)
            with t_l:
                st.markdown("**Completed Tasks**")
                if comp_tasks:
                    for item in comp_tasks:
                        st.write(f"✅ {item}")
                else:
                    st.caption("None completed yet.")
            with t_r:
                st.markdown("**Pending Tasks**")
                if pend_tasks:
                    for item in pend_tasks:
                        st.write(f"⏳ {item}")
                else:
                    st.caption("All checks completed.")

            if ver.get("outstanding_requirements"):
                st.warning(f"**Outstanding Requirements:** {ver['outstanding_requirements']}")

            if _has_perm(user, "run_replan"):
                if st.button("Run Replanning Agent", type="primary", use_container_width=True, key=f"replan_{selected_id}"):
                    try:
                        with st.spinner("Analyzing unfinished tasks & next actions..."):
                            run_replanning(token, selected_id)
                        st.success("Replanning recommendations updated.")
                        st.rerun()
                    except ApiClientError as exc:
                        if exc.status_code == 401:
                            on_auth_expired()
                            return
                        st.error(exc.message)
        else:
            st.info("No verification has been submitted for this incident yet.")

    # ---------------- REPLANNING PANEL ----------------
    st.divider()
    st.markdown("#### Replanning Agent Output")
    if replan:
        req = bool(replan.get("replanning_required", False))
        st.markdown(
            (
                '<span class="fs-pill fs-pill-amber">Human Approval Required</span> &nbsp; '
                + (
                    '<span class="fs-pill fs-pill-red">Follow-Up Action Needed</span>'
                    if req
                    else '<span class="fs-pill fs-pill-green">No Outstanding Tasks</span>'
                )
            ),
            unsafe_allow_html=True,
        )
        st.caption(str(replan.get("message", "")))

        steps = replan.get("recommended_next_steps") or []
        if steps:
            for step in steps:
                st.markdown(
                    f"""
                    <div class="fs-card" style="padding:0.85rem 1.1rem; margin-bottom:0.55rem; border-left:4px solid #0D7377;">
                        <strong style="color:#0B1F3A;">{html.escape(str(step.get('task', '')))}</strong>
                        <span style="float:right; font-size:0.78rem; color:#64748B;">Priority: {html.escape(str(step.get('priority', 'Standard')))}</span>
                        <p style="margin-top:0.3rem; color:#334155;">{html.escape(str(step.get('recommended_action', '')))}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        elif replan.get("pending_tasks"):
            for task in replan["pending_tasks"]:
                st.write(f"• {task}")
        else:
            st.success("All tracked response milestones are complete with no pending follow-ups.")
    else:
        st.info("Submit verification and click **Run Replanning Agent** to generate next-step recommendations.")

    # ---------------- VERIFICATION HISTORY ----------------
    st.divider()
    st.markdown("#### Verification Record History")
    try:
        hist_resp = fetch_verifications(token, selected_id)
        records = hist_resp.get("records", [])
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    if records:
        st.dataframe(
            pd.DataFrame([
                {
                    "Timestamp": r["created_at"],
                    "Status": r["verification_status"],
                    "Checks": f"{r['completed_checks']}/{r['total_checks']}",
                    "Mode": "Simulated" if r["is_simulated"] else "Coordinator",
                    "Verified By": f"{r['verified_by']} ({r['verified_role']})",
                    "Outstanding": r.get("outstanding_requirements") or "—",
                    "Notes": r.get("notes") or "—",
                }
                for r in records
            ]),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No historical verification submissions recorded in the database yet.")
