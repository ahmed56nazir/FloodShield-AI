"""Simplified Supplies (Resource Inventory) view for FloodShield AI Admin Portal."""

import pandas as pd
import streamlit as st

from frontend.services.api_client import (
    ApiClientError,
    add_resource_item,
    fetch_allocations,
    fetch_resources,
    review_allocation,
    update_resource_item,
)

CATEGORIES = [
    "Rescue Boats",
    "Rescue Teams",
    "Ambulances",
    "Medical Teams",
    "Food Supplies",
    "Drinking Water",
    "Temporary Shelters",
    "Emergency Equipment",
]

PROVINCES = [
    "Punjab",
    "Sindh",
    "Khyber Pakhtunkhwa",
    "Balochistan",
    "Gilgit Baltistan",
    "Azad Kashmir",
    "Islamabad",
]


def _has_perm(user: dict, perm: str) -> bool:
    return perm in (user.get("permissions") or [])


def render_resource_coordination(token: str, user: dict, incidents: list[dict], on_auth_expired) -> None:
    st.markdown("### Supplies & Equipment")
    st.caption("Demonstration stock levels only (not connected to real depots).")

    try:
        resources = fetch_resources(token).get("resources", [])
        pending = fetch_allocations(token, approval_status="Pending Approval").get("allocations", [])
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    # Show Pending Approvals prominently ONLY when something needs action.
    if pending:
        st.markdown(f"#### Waiting for Your Approval ({len(pending)})")
        can_approve = _has_perm(user, "approve_resources")
        for a in pending:
            c1, c2, c3 = st.columns([3.5, 0.9, 0.8])
            with c1:
                short = f" · Short by {a['shortage_quantity']}" if int(a.get("shortage_quantity", 0)) > 0 else ""
                st.write(f"**{a['incident_id']}** — {a['resource_name']} (send **{a['recommended_quantity']}** of {a['requested_quantity']}{short})")
            if can_approve:
                with c2:
                    if st.button("Approve", type="primary", key=f"sup_app_{a['allocation_id']}", use_container_width=True):
                        try:
                            review_allocation(token, a["allocation_id"], "Approve")
                            st.rerun()
                        except ApiClientError as exc:
                            st.error(exc.message)
                with c3:
                    if st.button("Reject", key=f"sup_rej_{a['allocation_id']}", use_container_width=True):
                        try:
                            review_allocation(token, a["allocation_id"], "Reject")
                            st.rerun()
                        except ApiClientError as exc:
                            st.error(exc.message)
        st.divider()

    # Clean inventory table with 2 simple filters
    fc1, fc2 = st.columns(2)
    with fc1:
        f_prov = st.selectbox("Province", ["All"] + PROVINCES, key="sup_prov")
    with fc2:
        f_cat = st.selectbox("Category", ["All"] + CATEGORIES, key="sup_cat")

    rows = [
        r for r in resources
        if (f_prov == "All" or r["province"] == f_prov)
        and (f_cat == "All" or r["category"] == f_cat)
    ]

    if rows:
        st.dataframe(
            pd.DataFrame([
                {
                    "Category": r["category"],
                    "Item": r["name"],
                    "District": r["district"],
                    "Province": r["province"],
                    "Available": f"{r['available_quantity']} / {r['total_quantity']} {r['unit']}",
                    "Status": r["availability_status"],
                    "Type": r["inventory_source"],
                }
                for r in rows
            ]),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No supplies match this filter.")

    if _has_perm(user, "manage_resources"):
        with st.expander("Add or Update Stock"):
            tab_add, tab_upd = st.tabs(["Add Item", "Update Quantity"])
            with tab_add:
                with st.form("sup_add_form"):
                    a1, a2 = st.columns(2)
                    with a1:
                        cat = st.selectbox("Category", CATEGORIES)
                        name = st.text_input("Item Name", placeholder="e.g. Water Pump")
                        prov = st.selectbox("Province", PROVINCES)
                    with a2:
                        dist = st.text_input("District", placeholder="e.g. Multan")
                        total_q = st.number_input("Total Quantity", min_value=0, value=10, step=1)
                        avail_q = st.number_input("Available Now", min_value=0, value=10, step=1)
                    if st.form_submit_button("Add Item", type="primary"):
                        try:
                            add_resource_item(
                                token,
                                {
                                    "category": cat,
                                    "name": name.strip(),
                                    "province": prov,
                                    "district": dist.strip(),
                                    "total_quantity": int(total_q),
                                    "available_quantity": int(avail_q),
                                    "unit": "units",
                                    "availability_status": "Available" if avail_q > 0 else "Unavailable",
                                    "inventory_source": "Simulated",
                                },
                            )
                            st.success("Added!")
                            st.rerun()
                        except ApiClientError as exc:
                            st.error(exc.message)

            with tab_upd:
                if resources:
                    sel = st.selectbox(
                        "Pick Item",
                        [r["resource_id"] for r in resources],
                        format_func=lambda rid: next(f"{r['name']} — {r['district']} ({r['available_quantity']}/{r['total_quantity']})" for r in resources if r["resource_id"] == rid),
                    )
                    cur = next(r for r in resources if r["resource_id"] == sel)
                    with st.form("sup_upd_form"):
                        u_total = st.number_input("Total Quantity", min_value=0, value=int(cur["total_quantity"]), step=1)
                        u_avail = st.number_input("Available Now", min_value=0, value=int(cur["available_quantity"]), step=1)
                        if st.form_submit_button("Save", type="primary"):
                            try:
                                update_resource_item(
                                    token,
                                    sel,
                                    {
                                        "total_quantity": int(u_total),
                                        "available_quantity": int(u_avail),
                                        "availability_status": "Available" if u_avail > 0 else "Unavailable",
                                    },
                                )
                                st.success("Updated!")
                                st.rerun()
                            except ApiClientError as exc:
                                st.error(exc.message)
