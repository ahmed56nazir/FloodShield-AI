import html

import streamlit as st

from frontend.components.styles import render_kpi_card
from frontend.services.api_client import (
    ApiClientError,
    fetch_agent_status,
    fetch_incident_clusters,
    run_ai_orchestration,
)


def _has_perm(user: dict, permission: str) -> bool:
    return permission in (user.get("permissions") or [])


def _render_workflow_strip(stages: list[str]) -> None:
    chips = []
    for idx, label in enumerate(stages):
        is_gate = label == "Human Approval"
        bg = "#FFFBEB" if is_gate else "#E6F4F4" if idx in (1, 2, 3, 4) else "#F1F5F9"
        border = "#B45309" if is_gate else "#0D7377" if idx in (1, 2, 3, 4) else "#CBD5E1"
        fg = "#92400E" if is_gate else "#0B1F3A"
        chips.append(
            f'<span style="display:inline-block; background:{bg}; border:1px solid {border}; '
            f'color:{fg}; padding:6px 11px; border-radius:6px; font-size:0.8rem; font-weight:600; '
            f'margin:3px 2px;">{html.escape(label)}</span>'
        )
    arrow = '<span style="color:#64748B; font-weight:700; margin:0 3px;">→</span>'
    st.markdown(
        f'<div class="fs-card" style="padding:0.9rem 1.1rem; text-align:center;">{arrow.join(chips)}</div>',
        unsafe_allow_html=True,
    )


def render_ai_coordination(token: str, user: dict, incidents: list[dict], on_auth_expired) -> None:
    st.markdown("### Multi-Agent AI Coordination")
    st.caption(
        "Orchestrate the end-to-end decision-support workflow with deterministic safety rules, "
        "non-merging geographic clustering, mandatory human approval, and optional Groq executive briefs."
    )

    try:
        sys_status = fetch_agent_status(token)
        cluster_data = fetch_incident_clusters(token)
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    _render_workflow_strip(sys_status.get("workflow", []))

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        groq_on = sys_status.get("groq_configured", False)
        render_kpi_card("Summary Mode", "Groq LLM" if groq_on else "Deterministic", tone="teal" if groq_on else "default")
    with k2:
        render_kpi_card("Candidate Clusters", cluster_data.get("total_clusters", 0), tone="high")
    with k3:
        render_kpi_card("Auto-Merge Policy", "Disabled", tone="green")
    with k4:
        render_kpi_card("Human Approval", "Mandatory", tone="critical")

    st.markdown("<div style='height:0.75rem;'></div>", unsafe_allow_html=True)

    tab_run, tab_clusters, tab_gov = st.tabs([
        "Run Coordination Pipeline",
        f"Incident Clusters ({cluster_data.get('total_clusters', 0)})",
        "Governance & Safety Rules",
    ])

    # ---------------- TAB 1: RUN PIPELINE ----------------
    with tab_run:
        if not incidents:
            st.info("No emergency incidents available yet.")
        elif not _has_perm(user, "run_triage"):
            st.info("Your role has read-only access and cannot run the AI coordination pipeline.")
        else:
            sel_id = st.selectbox(
                "Select Incident",
                [i["incident_id"] for i in incidents if i.get("incident_id")],
                format_func=lambda iid: next(
                    (
                        f"{iid} — {i.get('district')}, {i.get('province')} ({i.get('emergency_type')} | {i.get('status')})"
                        for i in incidents
                        if i["incident_id"] == iid
                    ),
                    iid,
                ),
                key="ai_orch_inc_sel",
            )
            include_llm = st.checkbox(
                "Generate advisory executive summary (uses Groq if GROQ_API_KEY is configured, otherwise deterministic fallback)",
                value=True,
            )

            if st.button("Run Multi-Agent Pipeline", type="primary"):
                try:
                    with st.spinner("Running Intake → Triage → Clustering → Resource Agent..."):
                        result = run_ai_orchestration(token, sel_id, include_llm_summary=include_llm)
                    st.session_state["last_ai_pipeline_result"] = result
                    st.success(
                        f"Pipeline completed for **{sel_id}** — Priority: **{result['priority']}**, "
                        f"queued **{result['allocations_queued']}** recommendation(s) at the Human Approval gate."
                    )
                except ApiClientError as exc:
                    if exc.status_code == 401:
                        on_auth_expired()
                        return
                    st.error(exc.message)

            last = st.session_state.get("last_ai_pipeline_result")
            if last and last.get("incident_id") == sel_id:
                st.markdown("#### Execution Trace")
                for step in last.get("pipeline_trace", []):
                    st.markdown(
                        f"""
                        <div class="fs-card" style="padding:0.75rem 1rem; margin-bottom:0.45rem; border-left:4px solid #0D7377;">
                            <strong style="color:#0B1F3A;">{html.escape(step['stage'])}</strong>
                            <span class="fs-pill fs-pill-teal" style="float:right;">{html.escape(step['status'])}</span>
                            <p style="margin-top:0.25rem; color:#334155;">{html.escape(step['detail'])}</p>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

                summary_obj = last.get("executive_summary")
                if summary_obj:
                    badge = (
                        '<span class="fs-pill fs-pill-teal">Groq LLM (Advisory)</span>'
                        if summary_obj.get("llm_used")
                        else '<span class="fs-pill fs-pill-navy">Deterministic Brief</span>'
                    )
                    st.markdown(f"#### Executive Coordinator Summary &nbsp; {badge}", unsafe_allow_html=True)
                    st.markdown(
                        f"""
                        <div class="fs-card" style="border-left:4px solid #0B1F3A;">
                            <p style="color:#1E293B; font-size:0.95rem;">{html.escape(str(summary_obj.get('summary', '')))}</p>
                            <p style="margin-top:0.5rem; font-size:0.8rem; color:#64748B;">{html.escape(str(summary_obj.get('note', '')))}</p>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

    # ---------------- TAB 2: CLUSTERS ----------------
    with tab_clusters:
        clusters = cluster_data.get("clusters", [])
        if not clusters:
            st.info("No geographic incident clusters detected across current reports.")
        else:
            st.caption(cluster_data.get("note", "Clusters are never merged automatically."))
            for cl in clusters:
                ids_str = ", ".join(cl.get("incident_ids", []))
                signals_html = "".join(f"<li>{html.escape(s)}</li>" for s in cl.get("similarity_signals", []))
                st.markdown(
                    f"""
                    <div class="fs-card" style="border-left:4px solid #B45309;">
                        <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px;">
                            <strong>{html.escape(cl['cluster_id'])} — {html.escape(str(cl['district']))}, {html.escape(str(cl['province']))} ({cl['incident_count']} reports)</strong>
                            <span class="fs-pill fs-pill-amber">Not Auto-Merged · Human Review Required</span>
                        </div>
                        <p style="margin-top:0.4rem; color:#334155;">
                            <strong>Reports:</strong> {html.escape(ids_str)} &nbsp;|&nbsp;
                            <strong>Total Affected:</strong> {cl['total_people_affected']} &nbsp;|&nbsp;
                            <strong>Total Injured:</strong> {cl['total_people_injured']}
                        </p>
                        <ul style="margin:0.4rem 0 0 1.2rem; font-size:0.88rem; color:#475569;">{signals_html}</ul>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    # ---------------- TAB 3: GOVERNANCE ----------------
    with tab_gov:
        st.markdown("#### Agent Responsibilities & Deterministic Safety Boundary")
        roles = [
            ("Intake Agent", "Deterministic", "Validates fields, normalizes locations, computes vulnerability ratios, and extracts life-safety keywords."),
            ("Triage Agent", "Deterministic", "Assigns Critical/High/Medium/Low priority using transparent, auditable rules. Cannot be overridden by an LLM."),
            ("Incident Clustering", "Deterministic", "Flags potentially related geographic reports for human review. Never automatically merges incidents."),
            ("Resource Agent", "Deterministic", "Matches needs & severity against live DB inventory (Simulated vs Verified) and detects shortages."),
            ("Human Approval Gate", "Mandatory", "Pauses operational workflow until an authorized Disaster Admin / Super Admin approves or rejects recommendations."),
            ("Verification Agent", "Deterministic", "Evaluates response completion checks (Pending / Partially Completed / Resolved) with simulated labels."),
            ("Replanning Agent", "Deterministic", "Identifies unfinished tasks and outstanding requirements and recommends next steps requiring approval."),
            ("Groq Advisory Summary", "Optional LLM", "Generates concise executive narrative briefs when GROQ_API_KEY is set; strictly advisory only."),
        ]
        for name, mode, desc in roles:
            pill_cls = "fs-pill-teal" if mode == "Deterministic" else "fs-pill-amber" if mode == "Mandatory" else "fs-pill-navy"
            st.markdown(
                f"""
                <div class="fs-card" style="padding:0.75rem 1rem; margin-bottom:0.45rem;">
                    <strong>{name}</strong> &nbsp; <span class="fs-pill {pill_cls}">{mode}</span>
                    <p style="margin-top:0.25rem;">{desc}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
