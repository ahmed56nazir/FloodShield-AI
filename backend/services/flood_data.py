"""
Historical Flood Intelligence Service (2022–2025).

Serves verified historical satellite flood extent datasets (District & Tehsil CSVs,
Variable Dictionary, and EPSG:4326 GeoPackage boundaries).

IMPORTANT: These are HISTORICAL monsoon observations (lower-bound VIIRS/UNOSAT
satellite estimates affected by cloud cover), NOT live flood alerts and NOT
predictive risk scores.
"""

from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from backend.services.gpkg_reader import (
    build_feature_collection,
    load_district_and_province_centroids,
    load_layer_geometries,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"
DISTRICT_FILE = DATA_DIR / "District_Level_Data.csv"
TEHSIL_FILE = DATA_DIR / "Tehsil_Level_Data.csv"
DICTIONARY_FILE = DATA_DIR / "Variable_Dictionary.csv"
DISTRICT_GPKG = DATA_DIR / "districts_flood_analysis.gpkg"
TEHSIL_GPKG = DATA_DIR / "tehsils_flood_analysis.gpkg"

DATA_LIMITATIONS = [
    "Historical satellite observations only (monsoon seasons 2022–2025) — NOT live flood alerts.",
    "Not a predictive risk model. Do not use historical flood percentages alone to determine emergency priority for an individual report.",
    "Flooded area (VIIRS/UNOSAT) represents conservative lower bounds because optical sensors cannot detect surface water beneath cloud cover.",
    "Administrative boundaries follow OCHA COD-AB definitions via pkmapr (WGS 84 / EPSG:4326).",
]


@lru_cache(maxsize=1)
def load_district_data() -> pd.DataFrame:
    return pd.read_csv(DISTRICT_FILE, encoding="utf-8-sig")


@lru_cache(maxsize=1)
def load_tehsil_data() -> pd.DataFrame:
    return pd.read_csv(TEHSIL_FILE, encoding="utf-8-sig")


@lru_cache(maxsize=1)
def load_variable_dictionary() -> pd.DataFrame:
    return pd.read_csv(DICTIONARY_FILE, encoding="cp1252")


def get_dataset_summary() -> dict[str, Any]:
    ddf = load_district_data()
    tdf = load_tehsil_data()
    return {
        "data_classification": "Historical (2022–2025)",
        "total_records": int(len(ddf)),
        "total_districts": int(ddf["district_code"].nunique()),
        "total_tehsil_records": int(len(tdf)),
        "total_tehsils": int(tdf["tehsil_code"].nunique()),
        "years_available": sorted(int(y) for y in ddf["year"].unique().tolist()),
        "provinces": sorted(ddf["province_name"].unique().tolist()),
        "max_district_pct_flooded": round(float(ddf["pct_flooded"].max()), 2),
        "max_tehsil_pct_flooded": round(float(tdf["pct_flooded"].max()), 2),
        "district_hotspot_counts": ddf["hotspot"].value_counts().to_dict(),
        "tehsil_hotspot_counts": tdf["hotspot"].value_counts().to_dict(),
        "limitations": DATA_LIMITATIONS,
    }


def get_yearly_trends(province: str | None = None) -> list[dict[str, Any]]:
    df = load_district_data()
    if province and province.lower() != "all":
        df = df[df["province_name"].str.lower() == province.strip().lower()]

    grouped = df.groupby("year", as_index=False).agg(
        total_districts=("district_code", "nunique"),
        total_area_km2=("area_km2", "sum"),
        total_flooded_km2=("flooded_km2", "sum"),
        average_pct_flooded=("pct_flooded", "mean"),
        max_pct_flooded=("pct_flooded", "max"),
        hotspots_99=("hotspot", lambda s: int((s == "Hot Spot (99%)").sum())),
        hotspots_95=("hotspot", lambda s: int((s == "Hot Spot (95%)").sum())),
    )
    grouped["significant_hotspots"] = grouped["hotspots_99"] + grouped["hotspots_95"]
    return grouped.round(2).to_dict(orient="records")


def get_province_statistics(year: int | None = None) -> list[dict[str, Any]]:
    df = load_district_data()
    if year is not None:
        df = df[df["year"] == int(year)]

    province_stats = df.groupby("province_name", as_index=False).agg(
        total_districts=("district_code", "nunique"),
        total_area_km2=("area_km2", "sum"),
        total_flooded_km2=("flooded_km2", "sum"),
        average_pct_flooded=("pct_flooded", "mean"),
        max_pct_flooded=("pct_flooded", "max"),
        significant_hotspots=("hotspot", lambda x: int((x != "Not Significant").sum())),
    )
    return province_stats.round(2).to_dict(orient="records")


def get_district_records(
    province: str | None = None,
    district: str | None = None,
    year: int | None = None,
) -> list[dict[str, Any]]:
    df = load_district_data()
    if province and province.lower() != "all":
        df = df[df["province_name"].str.lower() == province.strip().lower()]
    if district and district.lower() != "all":
        df = df[df["district_name"].str.lower() == district.strip().lower()]
    if year is not None:
        df = df[df["year"] == int(year)]

    columns = [
        "district_code",
        "district_name",
        "province_name",
        "year",
        "area_km2",
        "flooded_km2",
        "pct_flooded",
        "gi_z",
        "hotspot",
        "lisa_quad",
    ]
    return df[columns].round(3).to_dict(orient="records")


def get_top_districts(
    year: int | None = None,
    province: str | None = None,
    limit: int = 15,
) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 50))
    df = load_district_data()
    if province and province.lower() != "all":
        df = df[df["province_name"].str.lower() == province.strip().lower()]
    if year is not None:
        df = df[df["year"] == int(year)]
        top = df.sort_values("pct_flooded", ascending=False).head(safe_limit)
        cols = ["district_code", "district_name", "province_name", "year", "area_km2", "flooded_km2", "pct_flooded", "hotspot"]
        return top[cols].round(2).to_dict(orient="records")

    # Aggregated mean/max across all historical years (2022–2025)
    agg = df.groupby(["district_code", "district_name", "province_name"], as_index=False).agg(
        avg_pct_flooded=("pct_flooded", "mean"),
        max_pct_flooded=("pct_flooded", "max"),
        total_flooded_km2=("flooded_km2", "sum"),
        hotspot_years=("hotspot", lambda s: int((s != "Not Significant").sum())),
    )
    top = agg.sort_values("avg_pct_flooded", ascending=False).head(safe_limit)
    return top.round(2).to_dict(orient="records")


def get_tehsil_records(
    province: str | None = None,
    district: str | None = None,
    year: int | None = None,
) -> list[dict[str, Any]]:
    df = load_tehsil_data()
    if province and province.lower() != "all":
        df = df[df["province_name"].str.lower() == province.strip().lower()]
    if district and district.lower() != "all":
        df = df[df["district_name"].str.lower() == district.strip().lower()]
    if year is not None:
        df = df[df["year"] == int(year)]

    columns = [
        "tehsil_code",
        "tehsil_name",
        "district_name",
        "province_name",
        "year",
        "area_km2",
        "flooded_km2",
        "pct_flooded",
        "gi_z",
        "hotspot",
        "lisa_quad",
    ]
    return df[columns].round(3).to_dict(orient="records")


def get_variable_dictionary() -> list[dict[str, Any]]:
    df = load_variable_dictionary().fillna("")
    return df.to_dict(orient="records")


def get_historical_geojson(
    level: str = "district",
    year: int = 2022,
    province: str | None = None,
) -> dict[str, Any]:
    if level == "tehsil":
        records = get_tehsil_records(province=province, year=year)
        geoms = load_layer_geometries(
            str(TEHSIL_GPKG),
            "tehsils_flood_analysis",
            "tehsil_code",
            reference_year=2022,
            tolerance=0.012,
        )
        return build_feature_collection(records, geoms, "tehsil_code")

    records = get_district_records(province=province, year=year)
    geoms = load_layer_geometries(
        str(DISTRICT_GPKG),
        "districts_flood_analysis",
        "district_code",
        reference_year=2022,
        tolerance=0.015,
    )
    return build_feature_collection(records, geoms, "district_code")


def get_area_centroids() -> tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    """Return real (district_centroids, province_centroids) computed from EPSG:4326 GeoPackage."""
    return load_district_and_province_centroids(str(DISTRICT_GPKG))
