"""Scientific GeoJSON, CSV, and publication-grade PDF report export endpoints."""
import asyncio
import csv
from datetime import datetime, timezone
import io
import json
import logging
import re
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.limiter import limiter
from app.routers.analysis import (
    _require_city,
    run_full_analysis,
    run_historical_trend,
    run_seasonal_comparison,
)
from app.services.gemini_service import build_rule_based_advisory, get_cooling_advisory
from app.services.geocoding import slugify_city
from app.services.pdf_report import build_uhi_pdf_report

logger = logging.getLogger("uhi.export")
router = APIRouter(tags=["export"])

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(val: Any) -> Any:
    """Neutralize spreadsheet formula injection on untrusted string cells."""
    if isinstance(val, str) and val and val[0] in _CSV_FORMULA_PREFIXES:
        return f"'{val}"
    return val


@router.get("/api/export/geojson")
@limiter.limit("30/minute")
async def export_geojson(request: Request, city: str = Query(..., min_length=1, max_length=160)):
    """Export city bounding polygon and thermal hotspot features as RFC 7946 GeoJSON."""
    clean_city = _require_city(city)
    data = await run_full_analysis(clean_city)
    south, west, north, east = data["bbox"]
    slug = data.get("city_slug") or slugify_city(clean_city)

    features = [
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]],
            },
            "properties": {
                "feature_type": "city_study_extent",
                "city": data["city"],
                "uhi_intensity_c": data["uhi_intensity"],
                "urban_lst_c": data["urban_lst"],
                "rural_lst_c": data["rural_lst"],
                "peak_lst_c": data["peak_lst"],
                "avg_ndvi": data["avg_ndvi"],
                "avg_albedo": data["avg_albedo"],
                "night_uhi_c": data["diurnal"].get("night_uhi_intensity"),
                "exposed_population": data["population_exposure"].get("exposed_extreme_pop"),
                "data_mode": data["provenance"]["data_mode"],
            },
        }
    ]

    for idx, h in enumerate(data["hotspots"], start=1):
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [h["lng"], h["lat"]]},
                "properties": {
                    "feature_type": "thermal_hotspot",
                    "rank": idx,
                    "location": h["location"],
                    "zone": h["zone"],
                    "lst_c": h["lst"],
                    "lst_anomaly_c": h["lst_anomaly"],
                    "severity_tier": h["severity_tier"],
                    "severity_label": h["severity_label"],
                    "ndvi": h.get("ndvi"),
                    "ndbi": h.get("ndbi"),
                    "albedo": h.get("albedo"),
                    "pop_density_km2": h.get("pop_density"),
                    "heat_risk_score": h.get("heat_risk_score"),
                    "reason": h["reason"],
                },
            }
        )

    fc = {"type": "FeatureCollection", "features": features}
    return Response(
        content=json.dumps(fc, indent=2),
        media_type="application/geo+json",
        headers={"Content-Disposition": f'attachment; filename="uhi_{slug}.geojson"'},
    )


@router.get("/api/export/csv")
@limiter.limit("30/minute")
async def export_csv(request: Request, city: str = Query(..., min_length=1, max_length=160)):
    """Export city thermal metrics, zones, and hotspots as clean RFC 4180 CSV."""
    clean_city = _require_city(city)
    data = await run_full_analysis(clean_city)
    slug = data.get("city_slug") or slugify_city(clean_city)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["SECTION", "NAME", "METRIC_1", "VALUE_1", "METRIC_2", "VALUE_2", "METRIC_3", "VALUE_3", "NOTES"])
    writer.writerow([
        "SUMMARY",
        _csv_safe(data["city"]),
        "Day_UHI_C", data["uhi_intensity"],
        "Urban_LST_C", data["urban_lst"],
        "Rural_LST_C", data["rural_lst"],
        _csv_safe(f"Mode={data['provenance']['data_mode']}; Night_UHI={data['diurnal'].get('night_uhi_intensity')}; Exposed_Pop={data['population_exposure'].get('exposed_extreme_pop')}"),
    ])
    for z, v in data["zone_stats"].items():
        writer.writerow([
            "ZONE", _csv_safe(z),
            "Mean_LST_C", v["lst"],
            "Mean_NDVI", v["ndvi"],
            "Mean_Albedo", v.get("albedo", ""),
            _csv_safe(f"Area_Pct={v.get('area_pct', '')}"),
        ])
    for idx, h in enumerate(data["hotspots"], start=1):
        writer.writerow([
            "HOTSPOT", _csv_safe(f"#{idx} {h['location']}"),
            "LST_C", h["lst"],
            "Anomaly_C", h["lst_anomaly"],
            "Heat_Risk_Score", h["heat_risk_score"],
            _csv_safe(f"Zone={h['zone']}; Lat={h['lat']}; Lng={h['lng']}; Severity={h['severity_label']}"),
        ])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="uhi_{slug}.csv"'},
    )


@router.get("/api/export/pdf")
@limiter.limit("15/minute")
async def export_pdf(
    request: Request,
    city: str = Query(..., min_length=1, max_length=160),
    year: Optional[int] = Query(None, ge=2015),
    green_pct: float = Query(0.0, ge=0.0, le=50.0),
    roof_pct: float = Query(0.0, ge=0.0, le=80.0),
    water_pct: float = Query(0.0, ge=0.0, le=30.0),
    inline: bool = Query(False),
):
    """Generate and return a publication-grade multi-page vector PDF UHI assessment report."""
    clean_city = _require_city(city)
    current_year = datetime.now(timezone.utc).year
    target_year = min(2024, current_year) if year is None else year
    if target_year > current_year:
        raise HTTPException(
            status_code=422,
            detail=f"year must be less than or equal to {current_year}",
        )

    analysis = await run_full_analysis(clean_city)
    raw_short = (clean_city.split(",")[0] or analysis.get("city") or "city").strip()
    short_slug = re.sub(r"[^a-z0-9]+", "-", raw_short.lower()).strip("-")[:40]
    slug = short_slug or analysis.get("city_slug") or slugify_city(clean_city)

    async def _fetch_advisory() -> dict:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(
                    get_cooling_advisory,
                    clean_city,
                    analysis,
                    trusted_server_data=True,
                    force_refresh=False,
                ),
                timeout=18.0,
            )
        except Exception as exc:
            logger.warning("PDF export falling back to rule-based advisory for %s: %s", clean_city, exc)
            return {"suggestions": build_rule_based_advisory(clean_city, analysis)}

    trend_res, seasonal_res, adv_res = await asyncio.gather(
        run_historical_trend(clean_city),
        run_seasonal_comparison(clean_city, target_year),
        _fetch_advisory(),
        return_exceptions=True,
    )

    trend = trend_res if isinstance(trend_res, dict) else None
    seasonal = seasonal_res if isinstance(seasonal_res, dict) else None
    advisory_payload = (
        adv_res.get("suggestions")
        if isinstance(adv_res, dict) and isinstance(adv_res.get("suggestions"), dict)
        else build_rule_based_advisory(clean_city, analysis)
    )

    if isinstance(trend_res, Exception):
        logger.warning("PDF export continuing without trend data for %s: %s", clean_city, trend_res)
    if isinstance(seasonal_res, Exception):
        logger.warning("PDF export continuing without seasonal data for %s: %s", clean_city, seasonal_res)
    if isinstance(adv_res, Exception):
        logger.warning("PDF export continuing without advisory data for %s: %s", clean_city, adv_res)

    custom_sim_inputs = (
        {"green_pct": green_pct, "roof_pct": roof_pct, "water_pct": water_pct}
        if (green_pct > 0 or roof_pct > 0 or water_pct > 0)
        else None
    )

    pdf_bytes = await asyncio.to_thread(
        build_uhi_pdf_report,
        analysis,
        trend,
        seasonal,
        advisory_payload,
        custom_simulation_inputs=custom_sim_inputs,
    )
    disposition = "inline" if inline else "attachment"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="uhi_{slug}_report.pdf"',
            "Cache-Control": "no-store",
        },
    )
