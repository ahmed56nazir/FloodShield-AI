"""
Lightweight pure-Python GeoPackage (EPSG:4326) WKB -> GeoJSON reader.

Parses standard GeoPackage binary headers and ISO WKB Polygon/MultiPolygon
geometries using only Python's standard library (`sqlite3`, `struct`),
keeping memory usage low on 8 GB RAM laptops with zero GDAL dependency.
"""

import math
import sqlite3
import struct
from functools import lru_cache
from pathlib import Path
from typing import Any

_ENVELOPE_SIZES = {
    0: 0,   # No envelope
    1: 32,  # XY (4 doubles)
    2: 48,  # XYZ
    3: 48,  # XYM
    4: 64,  # XYZM
}


def _simplify_ring(ring: list[list[float]], tolerance: float) -> list[list[float]]:
    """Distance-based ring decimation guaranteeing RFC 7946 start/end closure."""
    if not ring:
        return ring
    if tolerance <= 0 or len(ring) <= 12:
        if len(ring) >= 3 and ring[0] != ring[-1]:
            return ring + [ring[0]]
        return ring
    kept = [ring[0]]
    tol_sq = tolerance * tolerance
    for pt in ring[1:-1]:
        dx = pt[0] - kept[-1][0]
        dy = pt[1] - kept[-1][1]
        if dx * dx + dy * dy >= tol_sq:
            kept.append(pt)
    if len(kept) < 3:
        result = list(ring)
    else:
        result = kept
        if ring[-1] != result[-1]:
            result.append(ring[-1])
    if result[0] != result[-1]:
        result.append(result[0])
    return result


def _parse_wkb_geometry(buf: memoryview, offset: int, tolerance: float) -> tuple[dict[str, Any], int]:
    byte_order = buf[offset]
    endian = "<" if byte_order == 1 else ">"
    geom_type = struct.unpack_from(f"{endian}I", buf, offset + 1)[0]
    offset += 5

    # Strip ISO Z/M/ZM offsets (1000/2000/3000) or EWKB SRID flag if present.
    has_srid = bool(geom_type & 0x20000000)
    if has_srid:
        offset += 4
        geom_type &= 0x0FFFFFFF
    base_type = geom_type % 1000
    dim_flags = geom_type // 1000
    coord_stride = 2 + (1 if dim_flags in (1, 2) else 2 if dim_flags == 3 else 0)
    fmt_pt = f"{endian}{coord_stride}d"
    pt_bytes = 8 * coord_stride

    if base_type == 3:  # Polygon
        num_rings = struct.unpack_from(f"{endian}I", buf, offset)[0]
        offset += 4
        rings = []
        for _ in range(num_rings):
            num_pts = struct.unpack_from(f"{endian}I", buf, offset)[0]
            offset += 4
            ring = []
            for _ in range(num_pts):
                vals = struct.unpack_from(fmt_pt, buf, offset)
                offset += pt_bytes
                ring.append([round(vals[0], 4), round(vals[1], 4)])
            rings.append(_simplify_ring(ring, tolerance))
        return {"type": "Polygon", "coordinates": rings}, offset

    if base_type == 6:  # MultiPolygon
        num_polys = struct.unpack_from(f"{endian}I", buf, offset)[0]
        offset += 4
        polys = []
        for _ in range(num_polys):
            geom, offset = _parse_wkb_geometry(buf, offset, tolerance)
            polys.append(geom["coordinates"])
        return {"type": "MultiPolygon", "coordinates": polys}, offset

    raise ValueError(f"Unsupported WKB geometry type: {geom_type}")


def gpkg_blob_to_geojson(blob: bytes, tolerance: float = 0.015) -> dict[str, Any]:
    if len(blob) < 8 or blob[:2] != b"GP":
        raise ValueError("Invalid GeoPackage geometry header.")
    flags = blob[3]
    envelope_indicator = (flags >> 1) & 0x07
    if envelope_indicator not in _ENVELOPE_SIZES:
        raise ValueError(f"Unsupported GeoPackage envelope indicator: {envelope_indicator}")
    wkb_offset = 8 + _ENVELOPE_SIZES[envelope_indicator]
    geometry, _ = _parse_wkb_geometry(memoryview(blob), wkb_offset, tolerance)
    return geometry


@lru_cache(maxsize=4)
def load_layer_geometries(
    gpkg_path_str: str,
    table_name: str,
    code_column: str,
    reference_year: int = 2022,
    tolerance: float = 0.015,
) -> dict[str, dict[str, Any]]:
    """
    Extract one simplified EPSG:4326 GeoJSON geometry per administrative code.
    Using a single reference year avoids duplicating identical boundary polygons 4x.
    """
    gpkg_path = Path(gpkg_path_str)
    geoms: dict[str, dict[str, Any]] = {}
    conn = sqlite3.connect(str(gpkg_path))
    try:
        rows = conn.execute(
            f'SELECT "{code_column}", geom FROM "{table_name}" WHERE year = ?',
            (reference_year,),
        ).fetchall()
        for code, blob in rows:
            if blob is None or code in geoms:
                continue
            geoms[str(code)] = gpkg_blob_to_geojson(blob, tolerance=tolerance)
    finally:
        conn.close()
    return geoms


def build_feature_collection(
    records: list[dict[str, Any]],
    geometries: dict[str, dict[str, Any]],
    code_key: str,
) -> dict[str, Any]:
    features = []
    for row in records:
        code = str(row.get(code_key, ""))
        geom = geometries.get(code)
        if geom is None:
            continue
        props = {
            k: (None if isinstance(v, float) and math.isnan(v) else v)
            for k, v in row.items()
        }
        features.append({
            "type": "Feature",
            "id": code,
            "properties": props,
            "geometry": geom,
        })
    return {"type": "FeatureCollection", "features": features}


def _ring_centroid_and_area(ring: list[list[float]]) -> tuple[float, float, float]:
    """Compute signed area and centroid of a lon/lat ring (auto-closing if needed)."""
    if len(ring) < 3:
        return 0.0, 0.0, 0.0
    closed = ring if ring[0] == ring[-1] else ring + [ring[0]]
    area2 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(len(closed) - 1):
        x0, y0 = closed[i][0], closed[i][1]
        x1, y1 = closed[i + 1][0], closed[i + 1][1]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area2) < 1e-12:
        xs = [p[0] for p in closed]
        ys = [p[1] for p in closed]
        return sum(xs) / len(xs), sum(ys) / len(ys), 0.0
    area = area2 / 2.0
    return cx / (3.0 * area2), cy / (3.0 * area2), abs(area)


def geometry_centroid(geom: dict[str, Any]) -> tuple[float, float] | None:
    """Return (lat, lon) centroid for a GeoJSON Polygon or MultiPolygon."""
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    polys = [coords] if gtype == "Polygon" else coords if gtype == "MultiPolygon" else []
    if not polys:
        return None

    weighted_lon = 0.0
    weighted_lat = 0.0
    total_area = 0.0
    fallback_pts: list[list[float]] = []

    for poly in polys:
        if not poly:
            continue
        outer = poly[0]
        if not outer:
            continue
        fallback_pts.extend(outer)
        lon, lat, area = _ring_centroid_and_area(outer)
        if area > 0:
            weighted_lon += lon * area
            weighted_lat += lat * area
            total_area += area

    if total_area > 0:
        return round(weighted_lat / total_area, 5), round(weighted_lon / total_area, 5)
    if fallback_pts:
        avg_lon = sum(p[0] for p in fallback_pts) / len(fallback_pts)
        avg_lat = sum(p[1] for p in fallback_pts) / len(fallback_pts)
        return round(avg_lat, 5), round(avg_lon, 5)
    return None


@lru_cache(maxsize=2)
def load_district_and_province_centroids(
    gpkg_path_str: str,
    table_name: str = "districts_flood_analysis",
    reference_year: int = 2022,
) -> tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    """
    Compute real (lat, lon) centroids directly from EPSG:4326 district polygons.
    Returns (district_centroids_by_lower_name, province_centroids_by_lower_name).
    """
    conn = sqlite3.connect(str(Path(gpkg_path_str)))
    district_map: dict[str, tuple[float, float]] = {}
    province_accum: dict[str, list[tuple[float, float]]] = {}
    try:
        rows = conn.execute(
            f'SELECT district_name, province_name, geom FROM "{table_name}" WHERE year = ?',
            (reference_year,),
        ).fetchall()
        for dist_name, prov_name, blob in rows:
            if not blob:
                continue
            geom = gpkg_blob_to_geojson(blob, tolerance=0.015)
            centroid = geometry_centroid(geom)
            if centroid is None:
                continue
            d_key = str(dist_name).strip().lower()
            p_key = str(prov_name).strip().lower()
            district_map[d_key] = centroid
            province_accum.setdefault(p_key, []).append(centroid)
    finally:
        conn.close()

    province_map = {
        p_key: (
            round(sum(pt[0] for pt in pts) / len(pts), 5),
            round(sum(pt[1] for pt in pts) / len(pts), 5),
        )
        for p_key, pts in province_accum.items()
        if pts
    }
    return district_map, province_map
