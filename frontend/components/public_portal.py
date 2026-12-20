import html
import uuid
from datetime import datetime

import streamlit as st

from frontend.components.styles import render_brand_bar
from frontend.services.api_client import (
    ApiClientError,
    submit_public_report,
    track_public_report,
)

PROVINCES = [
    "Punjab",
    "Sindh",
    "Khyber Pakhtunkhwa",
    "Balochistan",
    "Gilgit Baltistan",
    "Azad Kashmir",
    "Islamabad",
]

EMERGENCY_TYPES = [
    "Flood",
    "Trapped People",
    "Medical Emergency",
    "Infrastructure Damage",
    "Other",
]

HELP_NEEDED = [
    "Rescue boat",
    "Rescue team",
    "Medical assistance",
    "Ambulance",
    "Food",
    "Drinking water",
    "Shelter",
]


def _fmt_date(iso_value: str | None) -> str:
    if not iso_value:
        return "Just now"
    try:
        dt = datetime.fromisoformat(iso_value.replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y, %I:%M %p")
    except ValueError:
        return str(iso_value)


def _init_state() -> None:
    st.session_state.setdefault("public_page", "Home")
    st.session_state.setdefault("report_draft_key", str(uuid.uuid4()))
    st.session_state.setdefault("last_receipt", None)
    st.session_state.setdefault("last_tracking_token", None)
    st.session_state.setdefault("prefill_track_id", "")
    st.session_state.setdefault("prefill_track_token", "")
    st.session_state.setdefault("tracked_report", None)


def _render_top_nav() -> None:
    c1, c2, c3, _ = st.columns([1.0, 1.35, 1.25, 4.4])
    page = st.session_state.public_page
    with c1:
        if st.button("Home", type="primary" if page == "Home" else "secondary", use_container_width=True, key="pnav_home"):
            st.session_state.public_page = "Home"
            st.rerun()
    with c2:
        if st.button("Report Emergency", type="primary" if page == "Report" else "secondary", use_container_width=True, key="pnav_report"):
            st.session_state.public_page = "Report"
            st.rerun()
    with c3:
        if st.button("Track My Report", type="primary" if page == "Track" else "secondary", use_container_width=True, key="pnav_track"):
            st.session_state.public_page = "Track"
            st.rerun()


def _render_home() -> None:
    _, center, _ = st.columns([0.5, 5, 0.5])
    with center:
        st.markdown(
            """
            <div class="fs-hero" style="text-align:center; border-left:none; border-top:4px solid #0D7377; padding:2.4rem 2rem;">
                <h1>Need flood help?</h1>
                <p style="margin:0 auto; font-size:1.05rem;">
                    Report an emergency in under a minute, or check the status of a report you already sent.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        b1, b2 = st.columns(2, gap="medium")
        with b1:
            if st.button("Report an Emergency", type="primary", use_container_width=True, key="cta_report"):
                st.session_state.last_receipt = None
                st.session_state.last_tracking_token = None
                st.session_state.report_draft_key = str(uuid.uuid4())
                st.session_state.public_page = "Report"
                st.rerun()
            st.caption("Fill a short form and get a private Report ID & Secret Code.")

        with b2:
            if st.button("Track My Report", use_container_width=True, key="cta_track"):
                st.session_state.public_page = "Track"
                st.rerun()
            st.caption("Enter your Report ID & Secret Code to see updates for your report only.")

        st.markdown("<div style='height:1rem;'></div>", unsafe_allow_html=True)
        st.markdown(
            """
            <div class="fs-helpline">
                <span>In immediate danger? Don't wait online.</span>
                <span>Call <strong>Rescue 1122</strong></span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.caption(
            "Safety tip: Move to higher ground, avoid walking or driving through floodwater, and keep power off if water enters your home. "
            "*(Demo platform — does not dispatch real rescue teams.)*"
        )


def _render_receipt() -> None:
    receipt = st.session_state.last_receipt
    token = st.session_state.last_tracking_token
    ref = html.escape(str(receipt.get("reference_number", "")))
    loc = html.escape(f"{receipt.get('location', '')}, {receipt.get('district', '')}, {receipt.get('province', '')}")
    cat = html.escape(str(receipt.get("emergency_category", "")))

    _, center, _ = st.columns([0.6, 4.8, 0.6])
    with center:
        st.markdown(
            f"""
            <div class="fs-receipt">
                <span class="fs-pill fs-pill-green">Report Saved</span>
                <h2 style="margin:0.5rem 0 0.25rem 0; color:#0B1F3A;">Thank you — your report was received</h2>
                <p style="color:#475569; margin:0;">
                    {cat} · {loc} · {html.escape(_fmt_date(receipt.get('submitted_at')))}
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if token:
            st.info("Save both codes below so you can check your report status later. The Secret Code is shown only once.")
            c1, c2 = st.columns(2)
            with c1:
                st.caption("Your Report ID")
                st.code(receipt.get("reference_number", ""), language=None)
            with c2:
                st.caption("Your Secret Code")
                st.code(token, language=None)

        b1, b2 = st.columns(2)
        with b1:
            if st.button("Check Status Now", type="primary", use_container_width=True):
                st.session_state.prefill_track_id = receipt.get("reference_number", "")
                st.session_state.prefill_track_token = token or ""
                st.session_state.public_page = "Track"
                st.rerun()
        with b2:
            if st.button("Send Another Report", use_container_width=True):
                st.session_state.last_receipt = None
                st.session_state.last_tracking_token = None
                st.session_state.report_draft_key = str(uuid.uuid4())
                st.rerun()

        st.caption("Demo platform only — in real danger, call Rescue 1122.")


def _render_report_form() -> None:
    if st.session_state.last_receipt:
        _render_receipt()
        return

    _, center, _ = st.columns([0.5, 5, 0.5])
    with center:
        st.markdown("### Report an Emergency")
        st.caption("Your report is private. Only authorized coordinators can see it.")

        with st.form("citizen_emergency_form"):
            st.markdown("**1. Your Details & Location**")
            a1, a2 = st.columns(2)
            with a1:
                reporter_name = st.text_input("Your Name *", max_chars=100, placeholder="Full name")
                province = st.selectbox("Province *", PROVINCES)
                location = st.text_input("Village / Street / Landmark *", max_chars=200, placeholder="Where is the emergency?")
            with a2:
                contact_info = st.text_input("Phone Number (optional)", max_chars=120, placeholder="03XX-XXXXXXX")
                district = st.text_input("District *", max_chars=100, placeholder="e.g. Jacobabad")
                tehsil_village = st.text_input("Tehsil (optional)", max_chars=120, placeholder="e.g. Thul")

            st.markdown("**2. What Happened?**")
            b1, b2 = st.columns(2)
            with b1:
                emergency_type = st.selectbox("Type of Emergency *", EMERGENCY_TYPES)
                needs = st.multiselect("What Help Do You Need?", HELP_NEEDED)
            with b2:
                n1, n2 = st.columns(2)
                with n1:
                    people_affected = st.number_input("People Affected *", min_value=1, max_value=100000, value=1, step=1)
                    children = st.number_input("Children", min_value=0, max_value=100000, value=0, step=1)
                with n2:
                    people_injured = st.number_input("Injured", min_value=0, max_value=100000, value=0, step=1)
                    elderly = st.number_input("Elderly", min_value=0, max_value=100000, value=0, step=1)

            description = st.text_area(
                "Short Description *",
                max_chars=1500,
                height=90,
                placeholder="Tell us briefly what is happening (e.g. water entered our home, 2 people stuck on roof).",
            )

            submitted = st.form_submit_button("Send Emergency Report", type="primary", use_container_width=True)

        if submitted:
            if len(reporter_name.strip()) < 2:
                st.error("Please enter your name.")
                return
            if len(district.strip()) < 2:
                st.error("Please enter the district.")
                return
            if len(location.strip()) < 2:
                st.error("Please enter your village, street, or landmark.")
                return
            if children + elderly > people_affected:
                st.error("Children + elderly cannot be more than total people affected.")
                return
            if people_injured > people_affected:
                st.error("Injured people cannot be more than total people affected.")
                return
            if len(description.strip()) < 5:
                st.error("Please write a short description of the emergency.")
                return

            payload = {
                "reporter_name": reporter_name.strip(),
                "contact_info": contact_info.strip() or None,
                "province": province,
                "district": district.strip(),
                "tehsil_village": tehsil_village.strip() or None,
                "location": location.strip(),
                "emergency_type": emergency_type,
                "people_affected": int(people_affected),
                "children": int(children),
                "elderly": int(elderly),
                "people_injured": int(people_injured),
                "needs": needs,
                "description": description.strip(),
                "idempotency_key": st.session_state.report_draft_key,
            }

            try:
                with st.spinner("Sending your report..."):
                    result = submit_public_report(payload)
            except ApiClientError as exc:
                st.error(exc.message)
                return

            receipt = result.get("receipt")
            if not receipt:
                st.error("Could not confirm your report. Please try again.")
                return

            st.session_state.last_receipt = receipt
            st.session_state.last_tracking_token = result.get("tracking_token")
            st.session_state.report_draft_key = str(uuid.uuid4())
            st.rerun()

        st.caption("Demo platform only — for immediate danger, call **Rescue 1122**.")


def _render_track_page() -> None:
    _, center, _ = st.columns([0.7, 4.6, 0.7])
    with center:
        st.markdown("### Track My Report")
        st.caption("Enter the Report ID and Secret Code from your receipt.")

        with st.form("track_report_form"):
            c1, c2 = st.columns(2)
            with c1:
                ref_input = st.text_input("Report ID", value=st.session_state.prefill_track_id, placeholder="e.g. INC-0009")
            with c2:
                token_input = st.text_input("Secret Code", value=st.session_state.prefill_track_token, type="password", placeholder="Paste your secret code")
            lookup = st.form_submit_button("Check Status", type="primary", use_container_width=True)

        if lookup:
            if not ref_input.strip() or not token_input.strip():
                st.error("Please enter both your Report ID and Secret Code.")
            else:
                try:
                    with st.spinner("Checking status..."):
                        response = track_public_report(ref_input.strip(), token_input.strip())
                    st.session_state.tracked_report = response.get("report")
                    st.session_state.prefill_track_id = ""
                    st.session_state.prefill_track_token = ""
                except ApiClientError as exc:
                    st.session_state.tracked_report = None
                    st.error(exc.message)

        report = st.session_state.tracked_report
        if report:
            ref = html.escape(str(report.get("reference_number", "")))
            loc = html.escape(str(report.get("submitted_location", "")))
            cat = html.escape(str(report.get("emergency_category", "")))
            status_text = html.escape(str(report.get("public_status", "Report Received")))
            progress = max(0, min(100, int(report.get("progress_percent", 0))))

            st.markdown(
                f"""
                <div class="fs-card" style="border-top:3px solid #0D7377;">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                        <h3 style="margin:0;">{ref} · {cat}</h3>
                        <span class="fs-pill fs-pill-teal">{status_text}</span>
                    </div>
                    <p style="margin-top:0.35rem; color:#475569;">{loc}</p>
                    <p style="margin-top:0.45rem; color:#0F172A;">{html.escape(str(report.get('general_progress', '')))}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.progress(progress / 100.0, text=f"Progress: {progress}%")

            updates = report.get("public_updates", [])
            if updates:
                st.markdown("**Updates**")
                for item in updates:
                    st.markdown(
                        f"""
                        <div class="fs-card" style="padding:0.75rem 1rem; margin-bottom:0.45rem;">
                            <div style="font-size:0.78rem; color:#64748B;">
                                <strong style="color:#0D7377;">{html.escape(str(item.get('status', '')))}</strong> · {html.escape(_fmt_date(item.get('timestamp')))}
                            </div>
                            <p style="margin-top:0.2rem; color:#0F172A;">{html.escape(str(item.get('message', '')))}</p>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            st.caption("Demo platform only — does not dispatch real emergency teams.")


def render_public_portal() -> None:
    _init_state()
    render_brand_bar(subtitle="Citizen Flood Help Portal", badge_text="Public")
    _render_top_nav()

    page = st.session_state.public_page
    if page == "Report":
        _render_report_form()
    elif page == "Track":
        _render_track_page()
    else:
        _render_home()

    st.markdown('<div class="fs-footer"></div>', unsafe_allow_html=True)
    f1, f2 = st.columns([4.5, 1.3])
    with f1:
        st.caption("FloodShield AI · Demonstration Platform · Real emergency? Call Rescue 1122.")
    with f2:
        if st.button("Staff Login", key="goto_admin_portal", use_container_width=True):
            st.session_state.portal_mode = "admin"
            st.query_params["portal"] = "admin"
            st.rerun()
