"""Scientific GeoJSON and CSV data export endpoints."""
import csv
import io
import json
from typing import Any

from fastapi import APIRouter, Query, Request, Response

from app.limiter import limiter
from app.routers.analysis import _require_city, run_full_analysis
from app.services.geocoding import slugify_city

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
