"""Pure NumPy/SciPy scientific analytics: Landsat C2 L2 math, regression, NMS, severity tiers, climate seasons."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
import math
from typing import Optional

import numpy as np
from scipy import stats

SEVERITY_LABELS = [
    "Moderate",
    "Moderately Severe",
    "Severe",
    "Very Severe",
    "Extreme",
]

SEVERITY_PALETTE = [
    "#facc15",  # 1: Moderate
    "#fb923c",  # 2: Moderately Severe
    "#f97316",  # 3: Severe
    "#ea580c",  # 4: Very Severe
    "#dc2626",  # 5: Extreme
]

LST_PALETTE = ["#0ea5e9", "#22d3ee", "#fde047", "#fb923c", "#ef4444"]

# Liang (2001) shortwave broadband albedo mapping for Landsat 8/9 OLI bands
# TM/ETM+ Bands 1,3,4,5,7 -> OLI Bands SR_B2 (Blue), SR_B4 (Red), SR_B5 (NIR), SR_B6 (SWIR1), SR_B7 (SWIR2)
LIANG_OLI_BANDS: tuple[tuple[str, float], ...] = (
    ("SR_B2", 0.356),
    ("SR_B4", 0.130),
    ("SR_B5", 0.373),
    ("SR_B6", 0.085),
    ("SR_B7", 0.072),
)
LIANG_OLI_OFFSET = -0.0018


def scale_landsat_st_b10_c(dn: float) -> float:
    """Convert USGS Landsat Collection 2 Level-2 ST_B10 DN to degrees Celsius."""
    return float(dn) * 0.00341802 + 149.0 - 273.15


def scale_landsat_sr(dn: float) -> float:
    """Convert USGS Landsat Collection 2 Level-2 optical SR_B* DN to clamped [0, 1] reflectance."""
    return max(0.0, min(1.0, float(dn) * 0.0000275 - 0.2))


def compute_liang_albedo_oli(
    blue: float,
    red: float,
    nir: float,
    swir1: float,
    swir2: float,
) -> float:
    """Compute Liang (2001) shortwave broadband albedo from scaled Landsat 8/9 OLI reflectances."""
    val = (
        0.356 * float(blue)
        + 0.130 * float(red)
        + 0.373 * float(nir)
        + 0.085 * float(swir1)
        + 0.072 * float(swir2)
        + LIANG_OLI_OFFSET
    )
    return max(0.0, min(1.0, val))


def next_day_iso(date_str: str) -> str:
    """Return ISO date + 1 day for GEE's exclusive filterDate(start, end) upper bound."""
    return (date.fromisoformat(date_str) + timedelta(days=1)).isoformat()


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two WGS84 points in kilometers."""
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def classify_severity_tier(lst_anomaly: float) -> tuple[int, str]:
    """Classify pixel/zone temperature anomaly above rural/city baseline into 5 TPL tiers."""
    a = float(lst_anomaly)
    if a >= 5.5:
        return 5, "Extreme"
    if a >= 4.0:
        return 4, "Very Severe"
    if a >= 2.5:
        return 3, "Severe"
    if a >= 1.0:
        return 2, "Moderately Severe"
    return 1, "Moderate"


def compute_heat_risk_score(
    lst_anomaly: float,
    pop_density_km2: float = 0.0,
    ndvi: Optional[float] = None,
) -> float:
    """Compute composite 0–100 Heat-Equity Priority Score (Heat × Pop Density × Canopy Deficit)."""
    heat_norm = float(np.clip((float(lst_anomaly) + 1.0) / 8.0, 0.0, 1.0))
    pop_norm = float(np.clip(math.log1p(max(0.0, float(pop_density_km2))) / math.log1p(25000.0), 0.0, 1.0))
    ndvi_val = 0.15 if ndvi is None else float(ndvi)
    veg_deficit = float(np.clip((0.6 - ndvi_val) / 0.7, 0.0, 1.0))
    score = (0.50 * heat_norm + 0.30 * pop_norm + 0.20 * veg_deficit) * 100.0
    return round(float(np.clip(score, 0.0, 100.0)), 1)


def compute_ndvi_lst_regression(points: list[dict]) -> dict:
    """Compute OLS linear regression of LST vs NDVI using SciPy."""
    valid = [
        (float(p["ndvi"]), float(p["lst"]))
        for p in points
        if p.get("ndvi") is not None and p.get("lst") is not None
    ]
    n = len(valid)
    if n < 3:
        return {
            "pearson_r": 0.0,
            "r_squared": 0.0,
            "slope": 0.0,
            "slope_per_0_1_ndvi": 0.0,
            "intercept": 0.0,
            "p_value": 1.0,
            "sample_count": n,
            "interpretation": "Insufficient satellite samples to fit a statistically reliable NDVI–LST trend.",
        }

    xs = np.array([v[0] for v in valid], dtype=float)
    ys = np.array([v[1] for v in valid], dtype=float)
    if float(np.std(xs)) < 1e-6 or float(np.std(ys)) < 1e-6:
        return {
            "pearson_r": 0.0,
            "r_squared": 0.0,
            "slope": 0.0,
            "slope_per_0_1_ndvi": 0.0,
            "intercept": round(float(np.mean(ys)), 2),
            "p_value": 1.0,
            "sample_count": n,
            "interpretation": "Minimal spectral variance across sampled pixels.",
        }

    res = stats.linregress(xs, ys)
    r = float(res.rvalue)
    r2 = r ** 2
    slope_raw = float(res.slope)
    slope_01 = slope_raw * 0.1
    p_val = float(res.pvalue)

    if r <= -0.55 and p_val < 0.05:
        interp = (
            f"Strong vegetative cooling (r = {r:.2f}): each +0.10 NDVI gain corresponds "
            f"to {abs(slope_01):.2f}°C lower surface temperature."
        )
    elif r <= -0.25 and p_val < 0.05:
        interp = (
            f"Moderate vegetative cooling (r = {r:.2f}): +0.10 NDVI associates with "
            f"{abs(slope_01):.2f}°C cooler surfaces alongside built-material effects."
        )
    elif r < 0:
        interp = (
            f"Weak negative association (r = {r:.2f}): coastal humidity, bare soil, or "
            f"albedo variations dampen vegetation's linear effect."
        )
    else:
        interp = (
            f"Non-negative correlation (r = {r:.2f}): arid/water-rich landscape features "
            f"offset standard greenness cooling."
        )

    return {
        "pearson_r": round(r, 3),
        "r_squared": round(r2, 3),
        "slope": round(slope_raw, 4),
        "slope_per_0_1_ndvi": round(slope_01, 2),
        "intercept": round(float(res.intercept), 2),
        "p_value": round(p_val, 6),
        "sample_count": n,
        "interpretation": interp,
    }


def compute_linear_warming_trend(trend_points: list[dict]) -> tuple[Optional[float], Optional[float]]:
    """Compute urban LST warming rate (°C per decade) and OLS p-value."""
    valid = [
        (float(p["year"]), float(p["urban"]))
        for p in trend_points
        if p.get("urban") is not None
    ]
    if len(valid) < 3:
        return None, None
    years = np.array([v[0] for v in valid], dtype=float)
    temps = np.array([v[1] for v in valid], dtype=float)
    if float(np.std(years)) < 1e-6:
        return None, None
    if float(np.std(temps)) < 1e-6:
        return 0.0, 1.0
    res = stats.linregress(years, temps)
    if math.isnan(res.slope) or math.isinf(res.slope) or math.isnan(res.pvalue) or math.isinf(res.pvalue):
        return None, None
    return round(float(res.slope) * 10.0, 2), round(float(res.pvalue), 4)


def deduplicate_hotspots_nms(
    candidates: list[dict],
    bbox: list[float],
    top_k: int = 8,
) -> list[dict]:
    """Spatial Non-Maximum Suppression keeping hottest distinct urban neighborhoods."""
    if not candidates:
        return []

    south, west, north, east = bbox
    diag_km = max(1.0, haversine_km(south, west, north, east))
    min_sep_km = float(np.clip(diag_km * 0.06, 1.0, 5.0))

    ordered = sorted(candidates, key=lambda x: float(x["lst"]), reverse=True)
    selected: list[dict] = []
    selected_ids: set[int] = set()

    for c in ordered:
        if all(haversine_km(c["lat"], c["lng"], s["lat"], s["lng"]) >= min_sep_km for s in selected):
            selected.append(c)
            selected_ids.add(id(c))
            if len(selected) >= top_k:
                break

    if len(selected) < min(5, len(ordered)):
        relaxed = min_sep_km * 0.45
        for c in ordered:
            if id(c) in selected_ids:
                continue
            if all(haversine_km(c["lat"], c["lng"], s["lat"], s["lng"]) >= relaxed for s in selected):
                selected.append(c)
                selected_ids.add(id(c))
                if len(selected) >= top_k:
                    break

    return selected[:top_k]


def normalize_land_cover(raw_areas: dict[str, float]) -> dict[str, float]:
    """Normalize positive class areas so values are non-negative and sum to exactly 100.0%."""
    cleaned = {k: max(0.0, float(v or 0.0)) for k, v in raw_areas.items()}
    total = sum(cleaned.values())
    if total <= 0:
        return {k: 0.0 for k in cleaned}

    exact = {k: (v / total) * 100.0 for k, v in cleaned.items()}
    rounded = {k: round(v, 1) for k, v in exact.items()}
    diff = round(100.0 - sum(rounded.values()), 1)
    if abs(diff) >= 0.1:
        max_key = max(exact, key=lambda k: exact[k])
        rounded[max_key] = round(max(0.0, rounded[max_key] + diff), 1)
    return rounded


def get_climate_seasons(lat: float, lng: float, year: int) -> tuple[str, list[dict]]:
    """Return hemisphere & climate-zone aware seasonal date windows (leap-year safe)."""
    # South / Southeast Asian Monsoon belt
    if 5.0 <= lat <= 32.0 and 65.0 <= lng <= 105.0:
        feb_end = calendar.monthrange(year + 1, 2)[1]
        return (
            "Tropical Monsoon",
            [
                {"season": "Summer", "start": f"{year}-03-01", "end": f"{year}-05-31"},
                {"season": "Monsoon", "start": f"{year}-06-01", "end": f"{year}-09-30"},
                {"season": "Autumn", "start": f"{year}-10-01", "end": f"{year}-11-30"},
                {"season": "Winter", "start": f"{year}-12-01", "end": f"{year + 1}-02-{feb_end:02d}"},
            ],
        )
    if lat < 0.0:
        feb_end = calendar.monthrange(year, 2)[1]
        return (
            "Southern Hemisphere",
            [
                {"season": "Summer", "start": f"{year - 1}-12-01", "end": f"{year}-02-{feb_end:02d}"},
                {"season": "Autumn", "start": f"{year}-03-01", "end": f"{year}-05-31"},
                {"season": "Winter", "start": f"{year}-06-01", "end": f"{year}-08-31"},
                {"season": "Spring", "start": f"{year}-09-01", "end": f"{year}-11-30"},
            ],
        )
    feb_end = calendar.monthrange(year + 1, 2)[1]
    return (
        "Northern Hemisphere",
        [
            {"season": "Spring", "start": f"{year}-03-01", "end": f"{year}-05-31"},
            {"season": "Summer", "start": f"{year}-06-01", "end": f"{year}-08-31"},
            {"season": "Autumn", "start": f"{year}-09-01", "end": f"{year}-11-30"},
            {"season": "Winter", "start": f"{year}-12-01", "end": f"{year + 1}-02-{feb_end:02d}"},
        ],
    )


def get_peak_summer_window(lat: float, lng: float, year: int) -> tuple[str, str, str]:
    """Return (start_date, end_date, label) for consistent multi-year trend sampling."""
    if 5.0 <= lat <= 32.0 and 65.0 <= lng <= 105.0:
        return f"{year}-03-01", f"{year}-05-31", "Mar–May (Pre-Monsoon Peak)"
    if lat < 0.0:
        feb_end = calendar.monthrange(year, 2)[1]
        return f"{year - 1}-12-01", f"{year}-02-{feb_end:02d}", "Dec–Feb (Austral Summer)"
    return f"{year}-06-01", f"{year}-08-31", "Jun–Aug (Boreal Summer)"


def default_trend_years(lat: float, lng: float, now_dt: Optional[datetime] = None) -> list[int]:
    """Return dynamic 2015..end_year trend years based on current UTC date and peak season."""
    now = now_dt or datetime.now(timezone.utc)
    now_year = now.year
    today_iso = now.date().isoformat()
    season_start, _, _ = get_peak_summer_window(lat, lng, now_year)
    end_year = max(2015, now_year if today_iso >= season_start else now_year - 1)
    return list(range(2015, end_year + 1))


_ZONE_DRIVERS = {
    "CBD": "dense high-rise built fabric with narrow street canyons that trap longwave radiation, reduce sky-view factor, and store heat in concrete and asphalt",
    "Industrial": "expansive low-albedo warehouse roofs, paved yards, anthropogenic waste heat, and negligible tree canopy",
    "Residential": "closely packed masonry/concrete rooftops and paved streets with limited evaporative cooling",
    "Suburban": "mixed impervious surfaces with fragmented vegetative cover and exposed dry lots",
    "Parks": "vegetated terrain normally cooler than the urban matrix; elevated readings indicate dry soil, sparse canopy, or heat advection from adjacent roads",
    "Water": "surface water edge or shallow embankment where suspended sediment or adjacent paved banks raise radiant skin temperature",
    "Mixed": "heterogeneous urban corridor combining asphalt, roofs, and sparse vegetation",
}


def explain_hotspot(
    zone: str,
    lst: float,
    baseline_lst: float,
    ndvi: Optional[float] = None,
    ndbi: Optional[float] = None,
    albedo: Optional[float] = None,
    pop_density: Optional[float] = None,
) -> str:
    """Build an accurate, telemetry-grounded explanation of a hotspot's thermal drivers."""
    diff = float(lst) - float(baseline_lst)
    base_zone = zone.split("/")[0].strip()
    driver = _ZONE_DRIVERS.get(base_zone, _ZONE_DRIVERS["Mixed"])
    parts = [
        f"This {zone} sector reaches {float(lst):.1f}°C ({diff:+.1f}°C vs. rural baseline {float(baseline_lst):.1f}°C) due to {driver}."
    ]
    if ndvi is not None and float(ndvi) < 0.22:
        parts.append(f"Sparse vegetation (NDVI {float(ndvi):.2f}) limits latent evapotranspiration cooling.")
    if albedo is not None and float(albedo) < 0.16:
        parts.append(f"Low shortwave albedo ({float(albedo):.2f}) causes high solar absorption (>84%).")
    elif ndbi is not None and float(ndbi) > 0.08:
        parts.append(f"Elevated built-up index (NDBI {float(ndbi):.2f}) confirms dense thermal mass.")
    if pop_density is not None and float(pop_density) > 2000:
        parts.append(f"High residential exposure (~{int(round(pop_density)):,}/km²) amplifies heat-health vulnerability.")
    return " ".join(parts)
