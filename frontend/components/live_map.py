"""
Real interactive Pakistan map using Plotly MapLibre (Scattermap / Choroplethmap).

Supports three zero-key real basemaps:
  - Satellite (Esri World Imagery + boundaries/place labels)
  - Street (OpenStreetMap)
  - Light (Carto Positron)

Plots real-time incident report pins at actual EPSG:4326 district centroids
from districts_flood_analysis.gpkg (no fabricated coordinates).
"""

import plotly.graph_objects as go
import streamlit as st

from frontend.components.styles import COLORS
from frontend.services.api_client import (
    ApiClientError,
    fetch_flood_geojson,
    fetch_incident_map_points,
)

PAKISTAN_CENTER = dict(lat=30.3753, lon=69.3451)

ESRI_IMAGERY_TILES = [
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
]
ESRI_LABELS_TILES = [
    "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"
]

PRIORITY_COLORS = {
    "Critical": "#DC2626",
    "High": "#F59E0B",
    "Medium": "#0D9488",
    "Low": "#16A34A",
    "Unassessed": "#64748B",
}


def build_map_layout_config(basemap: str, *, center: dict | None = None, zoom: float = 4.6) -> dict:
    """Return Plotly `map` layout dictionary for Satellite, Street, or Light basemap."""
    target_center = center or PAKISTAN_CENTER
    if basemap == "Satellite":
        return dict(
            style="white-bg",
            center=target_center,
            zoom=zoom,
            layers=[
                dict(
                    below="traces",
                    sourcetype="raster",
                    sourceattribution="Tiles © Esri — World Imagery",
                    source=ESRI_IMAGERY_TILES,
                ),
                dict(
                    below="traces",
                    sourcetype="raster",
                    source=ESRI_LABELS_TILES,
                    opacity=0.85,
                ),
            ],
        )
    if basemap == "Street":
        return dict(
            style="open-street-map",
            center=target_center,
            zoom=zoom,
        )
    return dict(
        style="carto-positron",
        center=target_center,
        zoom=zoom,
    )


def render_live_operations_map(token: str, on_auth_expired) -> None:
    st.markdown("#### Live Pakistan Operations Map")
    c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.35, 0.95])
    with c1:
        basemap = st.selectbox(
            "Map View",
            ["Satellite", "Street", "Light"],
            key="live_map_basemap",
            label_visibility="collapsed",
        )
    with c2:
        prio_filter = st.selectbox(
            "Priority",
            ["All", "Critical", "High", "Medium", "Low", "Unassessed"],
            key="live_map_prio",
            label_visibility="collapsed",
        )
    with c3:
        overlay_choice = st.selectbox(
            "Flood Layer",
            ["No Flood Overlay", "2022 Floods (Historical)", "2023 Floods (Historical)", "2024 Floods (Historical)", "2025 Floods (Historical)"],
            key="live_map_overlay",
            label_visibility="collapsed",
        )
    with c4:
        if st.button("Refresh", use_container_width=True, key="live_map_refresh"):
            st.rerun()

    try:
        map_data = fetch_incident_map_points(token, priority=prio_filter)
        points = map_data.get("points", [])
        flood_geojson = None
        overlay_year = None
        if overlay_choice != "No Flood Overlay":
            overlay_year = int(overlay_choice.split()[0])
            flood_geojson = fetch_flood_geojson(token, level="district", year=overlay_year)
    except ApiClientError as exc:
        if exc.status_code == 401:
            on_auth_expired()
            return
        st.error(exc.message)
        return

    fig = go.Figure()

    # Optional historical district flood layer UNDER the live incident pins.
    if flood_geojson and flood_geojson.get("features"):
        feats = flood_geojson["features"]
        codes = [f["properties"]["district_code"] for f in feats]
        pcts = [float(f["properties"].get("pct_flooded") or 0.0) for f in feats]
        hover_poly = [
            f"<b>{f['properties'].get('district_name')}</b> ({f['properties'].get('province_name')})<br>"
            f"Historical {overlay_year}: {float(f['properties'].get('pct_flooded') or 0.0):.1f}% flooded"
            for f in feats
        ]
        fig.add_trace(
            go.Choroplethmap(
                geojson=flood_geojson,
                locations=codes,
                z=pcts,
                featureidkey="properties.district_code",
                colorscale=[
                    [0.0, "rgba(255,255,255,0.0)"],
                    [0.12, "rgba(20,184,166,0.38)"],
                    [0.45, "rgba(245,158,11,0.52)"],
                    [1.0, "rgba(185,28,28,0.68)"],
                ],
                zmin=0,
                zmax=max(20.0, max(pcts, default=20.0)),
                text=hover_poly,
                hoverinfo="text",
                marker_line_width=0.5,
                marker_line_color="rgba(255,255,255,0.45)" if basemap == "Satellite" else "rgba(71,85,105,0.4)",
                colorbar=dict(title=f"{overlay_year} %", x=1.01, thickness=12, len=0.65),
                name=f"{overlay_year} Historical",
            )
        )

    # Plot live incident pins grouped by priority so legend is interactive!
    for prio_name in ("Critical", "High", "Medium", "Low", "Unassessed"):
        group = [p for p in points if p.get("priority") == prio_name]
        if not group:
            continue

        lats = [p["lat"] for p in group]
        lons = [p["lon"] for p in group]
        sizes = [min(28, max(12, 10 + int(p.get("people_affected", 1)) * 0.65)) for p in group]
        hover_texts = [
            f"<b>{p['incident_id']} · {p['emergency_type']}</b><br>"
            f"Location: {p['location']}, {p['district']}, {p['province']}<br>"
            f"Priority: <b>{p['priority']}</b> | Status: {p['status']}<br>"
            f"People affected: {p['people_affected']} (Injured: {p['people_injured']})<br>"
            f"Needs: {', '.join(p.get('needs') or []) or 'Not specified'}<br>"
            f"<i>{p['coord_precision']}"
            + (" · slightly offset to separate pins" if p.get("marker_offset") else "")
            + "</i>"
            for p in group
        ]

        # Crisp white halo ring underneath so pins pop cleanly on satellite imagery.
        fig.add_trace(
            go.Scattermap(
                lat=lats,
                lon=lons,
                mode="markers",
                marker=dict(size=[s + 5 for s in sizes], color="#FFFFFF", opacity=0.92),
                hoverinfo="skip",
                showlegend=False,
            )
        )
        fig.add_trace(
            go.Scattermap(
                lat=lats,
                lon=lons,
                mode="markers",
                name=f"{prio_name} ({len(group)})",
                marker=dict(size=sizes, color=PRIORITY_COLORS[prio_name], opacity=0.96),
                text=hover_texts,
                hoverinfo="text",
            )
        )

    fig.update_layout(
        map=build_map_layout_config(basemap, center=PAKISTAN_CENTER, zoom=4.6),
        margin=dict(l=0, r=0, t=0, b=0),
        height=500,
        paper_bgcolor="#FFFFFF",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=0.01,
            xanchor="left",
            x=0.01,
            bgcolor="rgba(255,255,255,0.9)",
            bordercolor="#CBD5E1",
            borderwidth=1,
            font=dict(color=COLORS["navy"], size=11),
        ),
    )

    st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True, "displayModeBar": True})

    caption_bits = [f"Showing **{len(points)}** report(s) on real Pakistan **{basemap}** map."]
    caption_bits.append("Pins are placed at real district centers (exact citizen GPS is not collected).")
    if overlay_year:
        caption_bits.append(f"Shaded polygons show **{overlay_year} historical** satellite flood extent (not live alerts).")
    st.caption(" ".join(caption_bits))
