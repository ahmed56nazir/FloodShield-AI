import html

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.components.case_workspace import render_cases_workspace
from frontend.components.historical_intelligence import render_historical_intelligence
from frontend.components.live_map import render_live_operations_map
from frontend.components.resource_coordination import render_resource_coordination
from frontend.components.styles import COLORS, apply_chart_theme, render_brand_bar, render_kpi_card
from frontend.services.api_client import (
    ApiClientError,
    admin_login,
    admin_logout,
    create_user_account,
    fetch_audit_logs,
    fetch_current_user,
    fetch_incidents,
    fetch_users,
)

ROLE_OPTIONS = {
    "Super Admin": "super_admin",
    "Disaster Admin": "disaster_admin",
    "Response Coordinator": "response_coordinator",
    "Read-Only Analyst": "readonly_analyst",
}


def _clear_admin_session(notice: str | None = None) -> None:
    st.session_state.admin_token = None
    st.session_state.admin_user = None
    st.session_state.admin_auth_notice = notice


def _handle_session_expired() -> None:
    _clear_admin_session("Your session expired. Please sign in again.")
    st.rerun()


def _init_admin_state() -> None:
    st.session_state.setdefault("admin_token", None)
    st.session_state.setdefault("admin_user", None)
    st.session_state.setdefault("admin_auth_notice", None)
    st.session_state.setdefault("admin_page", "Overview")


def _has_perm(permission: str) -> bool:
    user = st.session_state.admin_user or {}
    return permission in (user.get("permissions") or [])


def _priority_of(incident: dict) -> str:
    triage = incident.get("triage")
    if isinstance(triage, dict) and triage.get("priority"):
        return str(triage["priority"])
    return str(incident.get("priority") or "Unassessed")


def _render_login_screen() -> None:
    render_brand_bar(subtitle="Staff Login", badge_text="Admin")

    _, center, _ = st.columns([1.4, 2.2, 1.4])
    with center:
        st.markdown("### Sign In")
        st.caption("Authorized staff only.")

        if st.session_state.admin_auth_notice:
            st.warning(st.session_state.admin_auth_notice)
            st.session_state.admin_auth_notice = None

        with st.form("admin_login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submit = st.form_submit_button("Sign In", type="primary", use_container_width=True)

        if submit:
            if not username.strip() or not password:
                st.error("Enter both username and password.")
            else:
                try:
                    with st.spinner("Signing in..."):
                        result = admin_login(username.strip(), password)
                    st.session_state.admin_token = result["access_token"]
                    st.session_state.admin_user = result["user"]
                    st.session_state.admin_page = "Overview"
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)

        if st.button("← Back to Citizen Portal", use_container_width=True):
            st.session_state.portal_mode = "public"
            st.query_params["portal"] = "public"
            st.rerun()


def _render_overview(token: str, incidents: list[dict]) -> None:
    st.markdown("### Overview")

    total = len(incidents)
    urgent = sum(1 for i in incidents if _priority_of(i) in ("Critical", "High"))
    resolved = sum(1 for i in incidents if i.get("status") == "Resolved")
    active = total - resolved

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Total Reports", total)
    with k2:
        render_kpi_card("Urgent (Critical / High)", urgent, tone="critical")
    with k3:
        render_kpi_card("Active / Pending", active, tone="teal")
    with k4:
        render_kpi_card("Resolved", resolved, tone="green")

    st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
    render_live_operations_map(token, _handle_session_expired)

    if not incidents:
        st.info("No reports submitted yet.")
        return

    df = pd.DataFrame([
        {
            "ID": i.get("incident_id"),
            "Province": i.get("province", "Unknown"),
            "District": i.get("district", "Unknown"),
            "Type": i.get("emergency_type", "Unknown"),
            "People": int(i.get("people_affected", 0) or 0),
            "Priority": _priority_of(i),
            "Status": i.get("status", "Received"),
        }
        for i in incidents
    ])

    st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
    c1, c2 = st.columns([1.3, 1], gap="medium")
    with c1:
        prov_counts = df.groupby("Province").size().reset_index(name="Reports")
        fig_prov = px.bar(
            prov_counts.sort_values("Reports", ascending=True),
            x="Reports",
            y="Province",
            orientation="h",
            color_discrete_sequence=[COLORS["navy"]],
        )
        apply_chart_theme(fig_prov, height=270, title="Reports by Province")
        st.plotly_chart(fig_prov, use_container_width=True)

    with c2:
        prio_counts = df.groupby("Priority").size().reset_index(name="Count")
        fig_prio = px.pie(
            prio_counts,
            names="Priority",
            values="Count",
            hole=0.55,
            color="Priority",
            color_discrete_map={
                "Critical": COLORS["red"],
                "High": COLORS["amber"],
                "Medium": COLORS["teal"],
                "Low": COLORS["green"],
                "Unassessed": "#94A3B8",
            },
        )
        apply_chart_theme(fig_prio, height=270, title="Priority Breakdown")
        fig_prio.update_layout(legend=dict(orientation="h", y=-0.12))
        st.plotly_chart(fig_prio, use_container_width=True)

    st.markdown("#### Recent Reports")
    st.dataframe(df.iloc[::-1].head(8), use_container_width=True, hide_index=True)

    if st.button("Open Cases to Review & Take Action →", type="primary"):
        st.session_state.admin_page = "Cases"
        st.rerun()


def _render_settings(token: str) -> None:
    st.markdown("### Admin Settings")
    tabs = []
    if _has_perm("manage_users"):
        tabs.append("Staff Accounts")
    if _has_perm("view_audit_logs"):
        tabs.append("Activity Log")

    if not tabs:
        st.info("No settings available for your role.")
        return

    tab_objs = st.tabs(tabs)
    for tab_name, tab_obj in zip(tabs, tab_objs):
        with tab_obj:
            if tab_name == "Staff Accounts":
                try:
                    users = fetch_users(token).get("users", [])
                except ApiClientError as exc:
                    st.error(exc.message)
                    continue
                if users:
                    st.dataframe(
                        pd.DataFrame([
                            {"Username": u["username"], "Name": u["full_name"], "Role": u["role_label"], "Active": "Yes" if u["is_active"] else "No"}
                            for u in users
                        ]),
                        use_container_width=True,
                        hide_index=True,
                    )
                with st.expander("Add Staff Account"):
                    with st.form("add_staff_simple"):
                        c1, c2 = st.columns(2)
                        with c1:
                            u_name = st.text_input("Username")
                            f_name = st.text_input("Full Name")
                        with c2:
                            r_lbl = st.selectbox("Role", list(ROLE_OPTIONS.keys()))
                            pw = st.text_input("Password (min 10 chars, Aa1)", type="password")
                        if st.form_submit_button("Create", type="primary"):
                            try:
                                create_user_account(
                                    token,
                                    {"username": u_name.strip(), "full_name": f_name.strip(), "role": ROLE_OPTIONS[r_lbl], "password": pw},
                                )
                                st.success("Account created!")
                                st.rerun()
                            except ApiClientError as exc:
                                st.error(exc.message)
            else:
                try:
                    logs = fetch_audit_logs(token, limit=100).get("logs", [])
                except ApiClientError as exc:
                    st.error(exc.message)
                    continue
                if logs:
                    st.dataframe(
                        pd.DataFrame([
                            {"When": e.get("created_at"), "Who": e.get("actor_username"), "Action": e.get("action"), "Target": f"{e.get('resource_type')}:{e.get('resource_id') or ''}"}
                            for e in logs
                        ]),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.caption("No activity yet.")


def render_admin_portal() -> None:
    _init_admin_state()
    token = st.session_state.admin_token

    if not token:
        _render_login_screen()
        return

    try:
        me_data = fetch_current_user(token)
        st.session_state.admin_user = me_data["user"]
    except ApiClientError as exc:
        if exc.status_code == 401:
            _handle_session_expired()
            return
        st.error(exc.message)
        return

    user = st.session_state.admin_user

    # Clean, focused 4–5 item navigation
    nav_items = ["Overview", "Cases", "Supplies"]
    if _has_perm("view_historical_data"):
        nav_items.append("Flood History")
    if _has_perm("manage_users") or _has_perm("view_audit_logs"):
        nav_items.append("Settings")

    if st.session_state.admin_page not in nav_items:
        st.session_state.admin_page = "Overview"
    active_page = st.session_state.admin_page

    with st.sidebar:
        st.markdown("### FloodShield AI")
        st.caption(f"{html.escape(user.get('full_name', user.get('username', 'Staff')))} · {user.get('role_label', '')}")
        st.divider()

        for item in nav_items:
            if st.button(
                item,
                use_container_width=True,
                type="primary" if item == active_page else "secondary",
                key=f"adm_nav_{item}",
            ):
                st.session_state.admin_page = item
                st.rerun()

        st.divider()
        if st.button("Citizen Portal", use_container_width=True, key="adm_to_pub"):
            st.session_state.portal_mode = "public"
            st.query_params["portal"] = "public"
            st.rerun()
        if st.button("Sign Out", use_container_width=True, key="adm_logout"):
            try:
                admin_logout(token)
            except ApiClientError:
                pass
            _clear_admin_session("Signed out.")
            st.rerun()

    render_brand_bar(subtitle=active_page, badge_text="Admin")

    if active_page == "Settings":
        _render_settings(token)
        return
    if active_page == "Flood History":
        render_historical_intelligence(token, _handle_session_expired)
        return

    try:
        incidents = fetch_incidents(token).get("incidents", [])
    except ApiClientError as exc:
        if exc.status_code == 401:
            _handle_session_expired()
            return
        st.error(exc.message)
        return

    if active_page == "Cases":
        render_cases_workspace(token, user, incidents, _handle_session_expired)
    elif active_page == "Supplies":
        render_resource_coordination(token, user, incidents, _handle_session_expired)
    else:
        _render_overview(token, incidents)
