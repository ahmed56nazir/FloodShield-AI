import sys
from pathlib import Path

# Ensure repository root is importable when launched via `streamlit run frontend/app.py`.
PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import streamlit as st

from frontend.components.admin_portal import render_admin_portal
from frontend.components.public_portal import render_public_portal
from frontend.components.styles import inject_global_styles

st.set_page_config(
    page_title="FloodShield AI",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="auto",
)

inject_global_styles()

# Sync initial portal mode from query parameter (?portal=admin).
if "portal_mode" not in st.session_state:
    qp = st.query_params.get("portal", "public")
    st.session_state.portal_mode = "admin" if qp == "admin" else "public"

if st.session_state.portal_mode == "admin":
    render_admin_portal()
else:
    render_public_portal()
