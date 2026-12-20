"""Simplified Historical Flood Map & Top Areas Explorer (2022–2025) with real Satellite/Street basemaps."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from frontend.components.live_map import PAKISTAN_CENTER, build_map_layout_config
from frontend.components.styles import COLORS, apply_chart_theme
from frontend.services.api_client import (
    ApiClientError,
    fetch_flood_geojson,
    fetch_flood_summary,
    fetch_flood_trends,
    fetch_top_districts,
)


def render_historical_intelligence(token: str, on_auth_expired) -> None:
    st.markdown("### Past Flood Map (2022–2025)")
    st.caption("Historical satellite flood data only — **not** live flood alerts or predictions.")

    try:
        summary = fetch_flood_summary(token)
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    years = summary.get("years_available", [2022, 2023, 2024, 2025])
    provinces = summary.get("provinces", [])

    # Clean 4-control bar
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        year = st.selectbox("Year", years, key="hf_year")
    with c2:
        prov = st.selectbox("Province", ["All"] + provinces, key="hf_prov")
    with c3:
        level = st.selectbox("Map Detail", ["District", "Tehsil"], key="hf_level").lower()
    with c4:
        basemap = st.selectbox("Map View", ["Satellite", "Street", "Light"], key="hf_basemap")

    try:
        with st.spinner("Loading Pakistan flood map..."):
            geojson = fetch_flood_geojson(token, level=level, year=int(year), province=prov)
        top_data = fetch_top_districts(token, year=int(year), province=prov, limit=10).get("districts", [])
        trends_data = fetch_flood_trends(token, province=prov).get("trends", [])
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    col_map, col_side = st.columns([1.45, 1], gap="medium")
    with col_map:
        features = geojson.get("features", [])
        if features:
            code_key = "tehsil_code" if level == "tehsil" else "district_code"
            name_key = "tehsil_name" if level == "tehsil" else "district_name"
            rows = [
                {
                    "code": f["properties"].get(code_key),
                    "name": f["properties"].get(name_key),
                    "province": f["properties"].get("province_name"),
                    "pct": float(f["properties"].get("pct_flooded") or 0.0),
                    "km2": float(f["properties"].get("flooded_km2") or 0.0),
                }
                for f in features
            ]
            mdf = pd.DataFrame(rows)
            fig = go.Figure(
                data=go.Choroplethmap(
                    geojson=geojson,
                    locations=mdf["code"],
                    z=mdf["pct"],
                    featureidkey=f"properties.{code_key}",
                    colorscale=[
                        [0.0, "rgba(241,245,249,0.20)"],
                        [0.2, "rgba(45,212,191,0.52)"],
                        [0.5, "rgba(13,148,136,0.68)"],
                        [0.8, "rgba(245,158,11,0.78)"],
                        [1.0, "rgba(185,28,28,0.88)"],
                    ],
                    zmin=0,
                    zmax=min(100.0, max(10.0, float(mdf["pct"].max()))),
                    text=[f"<b>{r['name']}</b> ({r['province']})<br>Flooded: {r['pct']:.1f}% ({r['km2']:.1f} km²)" for _, r in mdf.iterrows()],
                    hoverinfo="text",
                    marker_line_color="rgba(255,255,255,0.55)" if basemap == "Satellite" else "rgba(71,85,105,0.5)",
                    marker_line_width=0.5,
                    colorbar=dict(title="% Area"),
                )
            )
            fig.update_layout(
                map=build_map_layout_config(basemap, center=PAKISTAN_CENTER, zoom=4.6),
                title=f"{year} Historical Flood Extent ({level.title()}s · {basemap})",
                margin=dict(l=0, r=0, t=38, b=0),
                height=490,
                paper_bgcolor="#FFFFFF",
            )
            st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True, "displayModeBar": True})
        else:
            st.info("No map data for this selection.")

    with col_side:
        if top_data:
            tdf = pd.DataFrame(top_data)
            fig_top = px.bar(
                tdf.sort_values("pct_flooded", ascending=True),
                x="pct_flooded",
                y="district_name",
                orientation="h",
                color_discrete_sequence=[COLORS["teal"]],
                labels={"pct_flooded": "% Flooded", "district_name": ""},
            )
            apply_chart_theme(fig_top, height=250, title=f"Top 10 Most Flooded ({year})")
            st.plotly_chart(fig_top, use_container_width=True)

        if trends_data:
            trdf = pd.DataFrame(trends_data)
            fig_yr = px.bar(
                trdf,
                x="year",
                y="total_flooded_km2",
                color_discrete_sequence=[COLORS["navy"]],
                labels={"year": "Year", "total_flooded_km2": "km²"},
            )
            fig_yr.update_xaxes(type="category")
            apply_chart_theme(fig_yr, height=225, title="Total Flooded Area by Year")
            st.plotly_chart(fig_yr, use_container_width=True)

    with st.expander("About this data"):
        st.write(
            "Satellite monsoon observations from 2022–2025 (160 districts, 577 tehsils). "
            "Cloud cover can hide surface water, so values are conservative lower bounds. "
            "Never use historical district stats alone to decide urgency for an individual citizen report."
        )
