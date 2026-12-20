from typing import Literal

from fastapi import APIRouter, Depends, Query

from backend.core.security import require_permission
from backend.services.flood_data import (
    get_dataset_summary,
    get_district_records,
    get_historical_geojson,
    get_province_statistics,
    get_tehsil_records,
    get_top_districts,
    get_variable_dictionary,
    get_yearly_trends,
)

router = APIRouter(prefix="/api/flood", tags=["Historical Flood Intelligence"])


@router.get("/summary")
def flood_summary(
    current_user: dict = Depends(require_permission("view_historical_data")),
):
    return get_dataset_summary()


@router.get("/trends")
def yearly_trends(
    province: str | None = Query(default=None),
    current_user: dict = Depends(require_permission("view_historical_data")),
):
    return {"trends": get_yearly_trends(province=province)}


@router.get("/provinces")
def province_statistics(
    year: int | None = Query(default=None),
    current_user: dict = Depends(require_permission("view_historical_data")),
):
    return get_province_statistics(year=year)


@router.get("/districts")
def district_records(
    province: str | None = Query(default=None),
    district: str | None = Query(default=None),
    year: int | None = Query(default=None),
    current_user: dict = Depends(require_permission("view_historical_data")),
):
    return get_district_records(province=province, district=district, year=year)


@router.get("/top-districts")
def top_districts(
    year: int | None = Query(default=None),
    province: str | None = Query(default=None),
    limit: int = Query(default=15, ge=1, le=50),
    current_user: dict = Depends(require_permission("view_historical_data")),
):
    return {"districts": get_top_districts(year=year, province=province, limit=limit)}


@router.get("/tehsils")
def tehsil_records(
    province: str | None = Query(default=None),
    district: str | None = Query(default=None),
    year: int | None = Query(default=None),
    current_user: dict = Depends(require_permission("view_historical_data")),
):
    return get_tehsil_records(province=province, district=district, year=year)


@router.get("/dictionary")
def variable_dictionary(
    current_user: dict = Depends(require_permission("view_historical_data")),
):
    return {"variables": get_variable_dictionary()}


@router.get("/geojson")
def flood_geojson(
    level: Literal["district", "tehsil"] = Query(default="district"),
    year: int = Query(default=2022, ge=2022, le=2025),
    province: str | None = Query(default=None),
    current_user: dict = Depends(require_permission("view_historical_data")),
):
    return get_historical_geojson(level=level, year=year, province=province)
