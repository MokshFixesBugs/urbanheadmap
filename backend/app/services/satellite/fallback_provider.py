"""Deterministic physics-consistent fallback satellite provider + LRU-cached local PNG tile renderer."""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
import hashlib
import math
import struct
import threading
from typing import Optional
import zlib

import numpy as np

from app.services.analytics import (
    LST_PALETTE,
    SEVERITY_LABELS,
    SEVERITY_PALETTE,
    classify_severity_tier,
    compute_heat_risk_score,
    compute_linear_warming_trend,
    compute_ndvi_lst_regression,
    default_trend_years,
    explain_hotspot,
    get_climate_seasons,
    get_peak_summer_window,
    normalize_land_cover,
)
from app.services.geocoding import reverse_geocode, reverse_geocode_with_meta, slugify_city

_WARNING_MESSAGES = {
    "gee_unconfigured": (
        "Scientific Fallback Demo Mode active: GEE_PROJECT is not configured in backend/.env. "
        "Values use a deterministic latitude/climate urban-energy model; set GEE_PROJECT to enable live Landsat 8+9, ESA WorldCover, MODIS, and GHSL data."
    ),
    "forced_fallback": (
        "Scientific Fallback Demo Mode active: DATA_MODE is set to 'fallback'. "
        "Values use a deterministic latitude/climate urban-energy model."
    ),
    "gee_unavailable": (
        "Scientific Fallback Demo Mode active: Google Earth Engine credentials are unavailable or unauthenticated; "
        "serving deterministic urban-energy model telemetry."
    ),
}

_TILE_CACHE_MAX = 512
_tile_cache_lock = threading.Lock()
_tile_cache: OrderedDict[tuple, bytes] = OrderedDict()


def _city_seed(lat: float, lng: float) -> int:
    key = f"{round(lat, 2)}:{round(lng, 2)}"
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16)


def _climate_baseline_lst(lat: float, lng: float, rng: np.random.Generator) -> tuple[float, float, bool]:
    """Return (rural_lst_c, day_uhi_c, is_arid_oasis)."""
    abs_lat = abs(lat)
    base_rural = 35.5 - 0.34 * max(0.0, abs_lat - 12.0) + float(rng.uniform(-1.5, 1.5))

    is_arid = (18.0 <= abs_lat <= 35.0) and ((-118 <= lng <= -104) or (25 <= lng <= 60))
    if is_arid:
        base_rural += 4.5
        day_uhi = float(rng.uniform(-0.8, 2.2))
        return round(base_rural, 2), round(day_uhi, 2), day_uhi < 0

    day_uhi = float(rng.uniform(2.6, 5.8))
    return round(base_rural, 2), round(day_uhi, 2), False


def _city_baseline(lat: float, lng: float) -> tuple[float, float, bool]:
    """Shared deterministic city baseline across analyze, trend, and seasonal endpoints."""
    rng = np.random.default_rng(_city_seed(lat, lng))
    return _climate_baseline_lst(lat, lng, rng)


def _generate_hotspots_profile(city_info: dict, rng: np.random.Generator, rural_lst: float, urban_lst: float) -> list[dict]:
    south, west, north, east = city_info["bbox"]
    lat_c, lng_c = float(city_info["lat"]), float(city_info["lng"])
    dlat = (north - south) * 0.28
    dlng = (east - west) * 0.28

    templates = [
        ("CBD", 0.0, 0.0, 0.08, 0.20, 0.12, 16500.0, 4.8),
        ("Industrial", 0.38, -0.32, 0.06, 0.18, 0.13, 6200.0, 4.3),
        ("Residential", -0.30, 0.35, 0.14, 0.11, 0.15, 19800.0, 3.6),
        ("Industrial", -0.45, -0.25, 0.09, 0.16, 0.14, 7400.0, 3.3),
        ("Residential", 0.28, 0.42, 0.16, 0.09, 0.16, 14200.0, 2.9),
        ("Suburban", 0.55, -0.15, 0.21, 0.04, 0.18, 5600.0, 2.4),
    ]
    results = []
    for idx, (zone, fy, fx, ndvi_b, ndbi_b, alb_b, pop_b, boost) in enumerate(templates):
        h_lat = round(lat_c + fy * dlat + float(rng.uniform(-0.04, 0.04)) * dlat, 5)
        h_lng = round(lng_c + fx * dlng + float(rng.uniform(-0.04, 0.04)) * dlng, 5)
        h_lst = round(max(urban_lst, rural_lst) + boost + float(rng.uniform(-0.4, 0.8)), 1)
        anom = round(h_lst - rural_lst, 2)
        tier, tier_label = classify_severity_tier(anom)
        ndvi_v = round(float(np.clip(ndvi_b + rng.uniform(-0.03, 0.03), -0.05, 0.45)), 3)
        ndbi_v = round(float(np.clip(ndbi_b + rng.uniform(-0.03, 0.03), -0.1, 0.35)), 3)
        alb_v = round(float(np.clip(alb_b + rng.uniform(-0.02, 0.02), 0.08, 0.32)), 3)
        pop_d = round(pop_b * float(rng.uniform(0.85, 1.15)), 1)

        results.append(
            {
                "lat": h_lat,
                "lng": h_lng,
                "lst": h_lst,
                "lst_anomaly": anom,
                "severity_tier": tier,
                "severity_label": tier_label,
                "ndvi": ndvi_v,
                "ndbi": ndbi_v,
                "albedo": alb_v,
                "zone": zone,
                "location": f"{zone} Core #{idx + 1}",
                "pop_density": pop_d,
                "heat_risk_score": compute_heat_risk_score(anom, pop_d, ndvi_v),
                "reason": explain_hotspot(zone, h_lst, rural_lst, ndvi_v, ndbi_v, alb_v, pop_d),
            }
        )
    results.sort(key=lambda x: x["lst"], reverse=True)
    return results


def _evaluate_field_at_point(meta: dict, lat: float, lng: float, period: str = "after") -> dict:
    """Mathematically consistent cos(lat)-scaled spatial thermal/spectral field shared by tiles & /api/inspect."""
    lat_c = float(meta["lat"])
    lng_c = float(meta["lng"])
    cos_lat = max(math.cos(math.radians(lat_c)), 0.2)
    rural_lst = float(meta["rural_lst"])
    urban_lst = float(meta["urban_lst"])
    hotspots = meta["hotspots"]

    d_center_sq = ((lat - lat_c) / 0.14) ** 2 + (((lng - lng_c) * cos_lat) / 0.14) ** 2
    urban_dome = math.exp(-d_center_sq)

    plume = 0.0
    for idx, h in enumerate(hotspots):
        sigma = 0.032 if idx < 2 else 0.025
        dsq = ((lat - h["lat"]) / sigma) ** 2 + (((lng - h["lng"]) * cos_lat) / sigma) ** 2
        plume += max(0.0, h["lst"] - urban_lst) * math.exp(-dsq)

    park_lat = lat_c - 0.035
    park_lng = lng_c - 0.045 / cos_lat
    park_cool = 4.2 * math.exp(-(((lat - park_lat) / 0.028) ** 2 + (((lng - park_lng) * cos_lat) / 0.028) ** 2))

    wave = 0.45 * math.sin(lat * 85.0) * math.cos(lng * cos_lat * 85.0)

    lst = rural_lst + (urban_lst - rural_lst) * urban_dome + plume - park_cool + wave
    if period == "before":
        decade_delta_c = float(meta["decade_delta_c"]) if meta.get("decade_delta_c") is not None else 0.85
        lst -= decade_delta_c

    ndvi = float(np.clip(0.54 - 0.36 * urban_dome - 0.08 * min(plume / 3.0, 1.0) + 0.12 * park_cool + 0.03 * wave, -0.05, 0.78))
    albedo = float(np.clip(0.22 - 0.07 * urban_dome + 0.02 * wave, 0.08, 0.36))
    ndbi = float(np.clip(0.24 * urban_dome - 0.18 * (ndvi - 0.2), -0.25, 0.38))
    pop_density = round(max(120.0, 18500.0 * urban_dome * (1.0 - 0.15 * park_cool)), 1)

    return {
        "lst": lst,
        "ndvi": ndvi,
        "albedo": albedo,
        "ndbi": ndbi,
        "pop_density": pop_density,
        "urban_dome": urban_dome,
    }


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _interpolate_ramp(norm: np.ndarray, hex_colors: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Interpolate [0, 1] array across a multi-stop hex palette."""
    n = np.clip(norm, 0.0, 1.0)
    stops = np.linspace(0.0, 1.0, len(hex_colors))
    rgbs = np.array([_hex_to_rgb(c) for c in hex_colors], dtype=float)
    r = np.interp(n, stops, rgbs[:, 0]).astype(np.uint8)
    g = np.interp(n, stops, rgbs[:, 1]).astype(np.uint8)
    b = np.interp(n, stops, rgbs[:, 2]).astype(np.uint8)
    return r, g, b


def _encode_rgba_png(rgba: np.ndarray) -> bytes:
    """Encode an HxWx4 uint8 RGBA numpy array into valid PNG bytes using stdlib zlib."""
    height, width, _ = rgba.shape
    raw_rows = b"".join(b"\x00" + rgba[y].tobytes() for y in range(height))
    compressed = zlib.compress(raw_rows, level=6)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")


def render_fallback_tile_png(meta: dict, layer: str, z: int, x: int, y: int, size: int = 128) -> bytes:
    """Render a crisp 128x128 RGBA PNG slippy map tile with thread-safe LRU caching."""
    lat_c = float(meta["lat"])
    lng_c = float(meta["lng"])
    rural_lst = float(meta["rural_lst"])
    urban_lst = float(meta["urban_lst"])
    lmin = float(meta["lst_min"])
    lmax = float(meta["lst_max"])
    decade_delta_c = float(meta["decade_delta_c"]) if meta.get("decade_delta_c") is not None else 0.85

    cache_key = (
        round(lat_c, 5),
        round(lng_c, 5),
        tuple(round(float(v), 5) for v in meta["bbox"]),
        round(rural_lst, 2),
        round(urban_lst, 2),
        round(lmin, 1),
        round(lmax, 1),
        round(decade_delta_c, 2),
        len(meta.get("hotspots") or []),
        layer,
        int(z),
        int(x),
        int(y),
        int(size),
    )
    with _tile_cache_lock:
        hit = _tile_cache.get(cache_key)
        if hit is not None:
            _tile_cache.move_to_end(cache_key)
            return hit

    n_tiles = 2.0 ** z
    px = (np.arange(size, dtype=float) + 0.5) / size
    py = (np.arange(size, dtype=float) + 0.5) / size
    tx = x + px
    ty = y + py

    lng_arr = tx / n_tiles * 360.0 - 180.0
    lat_rad = np.arctan(np.sinh(np.pi * (1.0 - 2.0 * ty / n_tiles)))
    lat_arr = np.degrees(lat_rad)
    lng_grid, lat_grid = np.meshgrid(lng_arr, lat_arr)

    south, west, north, east = meta["bbox"]
    inside = (lat_grid >= south) & (lat_grid <= north) & (lng_grid >= west) & (lng_grid <= east)

    if not np.any(inside):
        png_bytes = _encode_rgba_png(np.zeros((size, size, 4), dtype=np.uint8))
    else:
        cos_lat = max(math.cos(math.radians(lat_c)), 0.2)
        urban_dome = np.exp(
            -(((lat_grid - lat_c) / 0.14) ** 2 + (((lng_grid - lng_c) * cos_lat) / 0.14) ** 2)
        )
        plume = np.zeros_like(lat_grid)
        for idx, h in enumerate(meta["hotspots"]):
            sigma = 0.032 if idx < 2 else 0.025
            dsq = ((lat_grid - h["lat"]) / sigma) ** 2 + (((lng_grid - h["lng"]) * cos_lat) / sigma) ** 2
            plume += max(0.0, h["lst"] - urban_lst) * np.exp(-dsq)

        park_lat = lat_c - 0.035
        park_lng = lng_c - 0.045 / cos_lat
        park_cool = 4.2 * np.exp(
            -(((lat_grid - park_lat) / 0.028) ** 2 + (((lng_grid - park_lng) * cos_lat) / 0.028) ** 2)
        )
        wave = 0.45 * np.sin(lat_grid * 85.0) * np.cos(lng_grid * cos_lat * 85.0)
        lst = rural_lst + (urban_lst - rural_lst) * urban_dome + plume - park_cool + wave

        if layer == "before":
            lst = lst - decade_delta_c

        alpha = np.where(inside, 210, 0).astype(np.uint8)

        if layer in ("lst", "before", "after"):
            norm = (lst - lmin) / max(1.0, lmax - lmin)
            r, g, b = _interpolate_ramp(norm, LST_PALETTE)
        elif layer == "severity":
            anom = lst - rural_lst
            tier_idx = np.zeros(anom.shape, dtype=int)
            tier_idx = np.where(anom >= 1.0, 1, tier_idx)
            tier_idx = np.where(anom >= 2.5, 2, tier_idx)
            tier_idx = np.where(anom >= 4.0, 3, tier_idx)
            tier_idx = np.where(anom >= 5.5, 4, tier_idx)
            pal_rgb = np.array([_hex_to_rgb(c) for c in SEVERITY_PALETTE], dtype=np.uint8)
            r = pal_rgb[tier_idx, 0]
            g = pal_rgb[tier_idx, 1]
            b = pal_rgb[tier_idx, 2]
            alpha = np.where(inside & (anom >= 0.0), 210, 0).astype(np.uint8)
        elif layer == "ndvi":
            ndvi = np.clip(
                0.54 - 0.36 * urban_dome - 0.08 * np.minimum(plume / 3.0, 1.0) + 0.12 * park_cool + 0.03 * wave,
                -0.2,
                0.8,
            )
            r, g, b = _interpolate_ramp((ndvi + 0.2) / 1.0, ["#ef4444", "#fde047", "#4ade80", "#15803d"])
        elif layer == "albedo":
            alb = np.clip(0.22 - 0.07 * urban_dome + 0.02 * wave, 0.05, 0.45)
            r, g, b = _interpolate_ramp((alb - 0.05) / 0.40, ["#1e1b4b", "#4338ca", "#38bdf8", "#f8fafc"])
        elif layer == "night_lst":
            night = (rural_lst - 8.5) + 3.2 * urban_dome + 0.35 * plume + 0.2 * wave
            nmin = float(meta["night_min"]) if meta.get("night_min") is not None else (lmin - 11.0)
            nmax = float(meta["night_max"]) if meta.get("night_max") is not None else (lmax - 11.0)
            r, g, b = _interpolate_ramp((night - nmin) / max(1.0, nmax - nmin), ["#0f172a", "#1d4ed8", "#f97316", "#ef4444"])
        else:  # vulnerability
            anom = lst - rural_lst
            ndvi = np.clip(
                0.54 - 0.36 * urban_dome - 0.08 * np.minimum(plume / 3.0, 1.0) + 0.12 * park_cool,
                -0.2,
                0.8,
            )
            pop_density = np.maximum(120.0, 18500.0 * urban_dome * (1.0 - 0.15 * park_cool))
            anom_norm = np.clip((anom + 1.0) / 8.0, 0.0, 1.0)
            pop_norm = np.clip(np.log1p(pop_density) / math.log1p(25000.0), 0.0, 1.0)
            veg_def = np.clip((0.6 - ndvi) / 0.7, 0.0, 1.0)
            score = (0.50 * anom_norm + 0.30 * pop_norm + 0.20 * veg_def) * 100.0
            norm = np.clip((score - 10.0) / 80.0, 0.0, 1.0)
            r, g, b = _interpolate_ramp(norm, ["#0284c7", "#facc15", "#f97316", "#b91c1c"])

        rgba = np.stack([r, g, b, alpha], axis=-1)
        png_bytes = _encode_rgba_png(rgba)

    with _tile_cache_lock:
        _tile_cache[cache_key] = png_bytes
        if len(_tile_cache) > _TILE_CACHE_MAX:
            _tile_cache.popitem(last=False)
    return png_bytes


class FallbackSatelliteProvider:
    """Deterministic climate-calibrated fallback EO provider (explicitly badged)."""

    mode = "fallback_demo"

    def __init__(self, reason: str = "gee_unconfigured"):
        self.reason = reason

    def analyze_city(self, city_info: dict, resolve_names: bool = True) -> dict:
        lat_c = float(city_info["lat"])
        lng_c = float(city_info["lng"])
        seed = _city_seed(lat_c, lng_c)
        rng = np.random.default_rng(seed)

        rural_lst, day_uhi, oasis = _climate_baseline_lst(lat_c, lng_c, rng)
        urban_lst = round(rural_lst + day_uhi, 2)
        slug = slugify_city(city_info["city"])

        hotspots = _generate_hotspots_profile(city_info, rng, rural_lst, urban_lst)
        if resolve_names:
            uncached_calls = 0
            for h in hotspots[:5]:
                loc, from_cache = reverse_geocode_with_meta(
                    h["lat"], h["lng"], allow_network=(uncached_calls < 3)
                )
                if not from_cache and uncached_calls < 3:
                    uncached_calls += 1
                if loc:
                    h["location"] = loc

        peak_lst = round(max(h["lst"] for h in hotspots), 2)
        p90_lst = round(urban_lst + max(2.2, abs(day_uhi) * 0.7), 2)
        avg_ndvi = round(float(rng.uniform(0.14, 0.29)), 3)
        avg_albedo = round(float(rng.uniform(0.14, 0.21)), 3)

        zone_stats = {
            "CBD": {"lst": round(urban_lst + 3.2, 2), "ndvi": round(max(0.04, avg_ndvi - 0.14), 3), "albedo": round(avg_albedo - 0.03, 3), "area_pct": 12.5},
            "Industrial": {"lst": round(urban_lst + 2.6, 2), "ndvi": round(max(0.05, avg_ndvi - 0.12), 3), "albedo": round(avg_albedo - 0.02, 3), "area_pct": 15.0},
            "Residential": {"lst": round(urban_lst + 1.1, 2), "ndvi": round(avg_ndvi - 0.04, 3), "albedo": avg_albedo, "area_pct": 33.5},
            "Suburban": {"lst": round(rural_lst + 0.8, 2), "ndvi": round(avg_ndvi + 0.08, 3), "albedo": round(avg_albedo + 0.02, 3), "area_pct": 21.0},
            "Parks": {"lst": round(rural_lst - 2.4, 2), "ndvi": round(min(0.75, avg_ndvi + 0.34), 3), "albedo": round(avg_albedo + 0.03, 3), "area_pct": 12.0},
            "Water": {"lst": round(rural_lst - 4.1, 2), "ndvi": -0.14, "albedo": 0.07, "area_pct": 6.0},
        }

        built_pct = float(rng.uniform(44.0, 62.0))
        veg_pct = float(rng.uniform(22.0, 36.0))
        water_pct = float(rng.uniform(4.0, 11.0))
        bare_pct = float(rng.uniform(5.0, 12.0))
        mixed_pct = max(2.0, 100.0 - (built_pct + veg_pct + water_pct + bare_pct))
        land_cover = normalize_land_cover(
            {
                "Built-up": built_pct,
                "Vegetation": veg_pct,
                "Water": water_pct,
                "Bare Soil": bare_pct,
                "Mixed": mixed_pct,
            }
        )
        built_up_area_km2 = round(city_info["city_area_km2"] * (land_cover["Built-up"] / 100.0), 2)

        ndvis = np.clip(rng.normal(avg_ndvi + 0.08, 0.16, size=200), -0.08, 0.74)
        slope = -11.5 if not oasis else -6.5
        lsts = (urban_lst + 2.2) + slope * (ndvis - avg_ndvi) + rng.normal(0.0, 1.35, size=200)
        scatter_pts = [{"ndvi": round(float(x), 3), "lst": round(float(y), 2)} for x, y in zip(ndvis, lsts)]
        regression = compute_ndvi_lst_regression(scatter_pts)

        night_r = round(rural_lst - 9.8, 2)
        night_uhi = round(float(rng.uniform(2.1, 4.4)), 2)
        night_u = round(night_r + night_uhi, 2)

        total_pop = int(round(city_info["city_area_km2"] * float(rng.uniform(2800, 9200))))
        exposed_pct = round(float(rng.uniform(14.0, 29.0)), 1)
        exposed_pop = int(round(total_pop * exposed_pct / 100.0))

        lst_min = round(rural_lst - 5.5, 1)
        lst_max = round(max(peak_lst + 1.0, lst_min + 14.0), 1)
        night_min = round(lst_min - 11.0, 1)
        night_max = round(lst_max - 11.0, 1)
        decade_delta_c = round(float(rng.uniform(0.75, 1.55)), 2)
        baseline_lst = round(urban_lst - decade_delta_c, 2)

        base_tile = f"/api/tiles/fallback/{slug}"
        tile_urls = {
            "lst_tile_url": f"{base_tile}/lst/{{z}}/{{x}}/{{y}}.png",
            "severity_tile_url": f"{base_tile}/severity/{{z}}/{{x}}/{{y}}.png",
            "ndvi_tile_url": f"{base_tile}/ndvi/{{z}}/{{x}}/{{y}}.png",
            "albedo_tile_url": f"{base_tile}/albedo/{{z}}/{{x}}/{{y}}.png",
            "night_lst_tile_url": f"{base_tile}/night_lst/{{z}}/{{x}}/{{y}}.png",
            "vulnerability_tile_url": f"{base_tile}/vulnerability/{{z}}/{{x}}/{{y}}.png",
            "before_tile_url": f"{base_tile}/before/{{z}}/{{x}}/{{y}}.png",
            "after_tile_url": f"{base_tile}/after/{{z}}/{{x}}/{{y}}.png",
        }

        today_date = datetime.now(timezone.utc).date()
        now_year = today_date.year
        today_iso = today_date.isoformat()
        warning_text = _WARNING_MESSAGES.get(self.reason, _WARNING_MESSAGES["gee_unconfigured"])

        return {
            "city": city_info["city"],
            "city_slug": slug,
            "lat": lat_c,
            "lng": lng_c,
            "bbox": city_info["bbox"],
            "uhi_intensity": round(day_uhi, 2),
            "urban_lst": urban_lst,
            "rural_lst": rural_lst,
            "peak_lst": peak_lst,
            "p90_lst": p90_lst,
            "avg_ndvi": avg_ndvi,
            "avg_albedo": avg_albedo,
            "hotspot_count": len(hotspots),
            "zone_stats": zone_stats,
            "land_cover": land_cover,
            "hotspots": hotspots,
            "scatter": scatter_pts,
            "regression": regression,
            "tile_urls": tile_urls,
            "tile_vis": {
                "lst_min": lst_min,
                "lst_max": lst_max,
                "lst_palette": LST_PALETTE,
                "severity_labels": SEVERITY_LABELS,
                "severity_palette": SEVERITY_PALETTE,
                "ndvi_min": -0.2,
                "ndvi_max": 0.8,
                "albedo_min": 0.05,
                "albedo_max": 0.45,
                "night_min": night_min,
                "night_max": night_max,
                "before_period": "2015–2017",
                "after_period": f"{now_year - 2}–{now_year}",
                "baseline_lst": baseline_lst,
                "current_lst": urban_lst,
                "decade_delta_c": decade_delta_c,
            },
            "diurnal": {
                "day_urban_lst": urban_lst,
                "day_rural_lst": rural_lst,
                "day_uhi_intensity": round(day_uhi, 2),
                "night_urban_lst": night_u,
                "night_rural_lst": night_r,
                "night_uhi_intensity": night_uhi,
                "modis_day_uhi": round(day_uhi * 0.88, 2),
                "oasis_effect": oasis,
            },
            "population_exposure": {
                "total_population": total_pop,
                "exposed_extreme_pop": exposed_pop,
                "exposed_pct": exposed_pct,
                "mean_pop_density_km2": round(total_pop / max(1.0, city_info["city_area_km2"]), 1),
                "mean_building_height_m": round(float(rng.uniform(7.5, 19.5)), 1),
            },
            "provenance": {
                "data_mode": "fallback_demo",
                "provider_label": "Scientific Fallback Model",
                "warning": warning_text,
                "sensors": [
                    "Landsat 8+9 C2 L2 Physics Model",
                    "ESA WorldCover Structural Priors",
                    "MODIS Day/Night Diurnal Model",
                    "GHSL Exposure Priors",
                ],
                "scene_count": 24,
                "landsat8_count": 14,
                "landsat9_count": 10,
                "date_start": f"{now_year - 2}-01-01",
                "date_end": today_iso,
                "lst_uncertainty_c": 1.35,
                "elevation_band_m": 150.0,
                "rural_reference_method": "Elevation-matched (±150m) non-urban 10km buffer (Demo Model)",
                "city_area_km2": city_info["city_area_km2"],
                "built_up_area_km2": built_up_area_km2,
                "max_cloud_cover": 35,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            },
        }

    def get_historical_trend(self, city_info: dict, years: list[int] | None = None) -> dict:
        lat_c, lng_c = float(city_info["lat"]), float(city_info["lng"])
        if years is None:
            years = default_trend_years(lat_c, lng_c)

        rural_lst, day_uhi, _ = _city_baseline(lat_c, lng_c)
        rng = np.random.default_rng(_city_seed(lat_c, lng_c) + 7)
        _, _, season_label = get_peak_summer_window(lat_c, lng_c, years[-1])

        base_urb = rural_lst + day_uhi - 1.0
        trend = []
        for idx, yr in enumerate(years):
            el_nino = 0.45 * math.sin(idx * 1.15)
            u = round(base_urb + idx * 0.11 + el_nino + float(rng.uniform(-0.35, 0.35)), 2)
            s = round(rural_lst + day_uhi * 0.48 + idx * 0.07 + el_nino * 0.9 + float(rng.uniform(-0.3, 0.3)), 2)
            g = round(rural_lst - 0.9 + idx * 0.04 + el_nino * 0.8 + float(rng.uniform(-0.3, 0.3)), 2)
            trend.append(
                {
                    "year": yr,
                    "urban": u,
                    "suburban": s,
                    "green": g,
                    "suhi": round(u - g, 2),
                    "scene_count": int(rng.integers(5, 16)),
                }
            )

        rate, p_val = compute_linear_warming_trend(trend)
        return {
            "city": city_info["city"],
            "trend": trend,
            "warming_rate_per_decade_c": rate,
            "p_value": p_val,
            "season_window": season_label,
            "provenance_mode": "fallback_demo",
        }

    def get_seasonal_data(self, city_info: dict, year: int = 2024) -> dict:
        lat_c, lng_c = float(city_info["lat"]), float(city_info["lng"])
        rural_lst, day_uhi, _ = _city_baseline(lat_c, lng_c)
        rng = np.random.default_rng(_city_seed(lat_c, lng_c) + year)
        regime, windows = get_climate_seasons(lat_c, lng_c, year)
        today_iso = datetime.now(timezone.utc).date().isoformat()

        offsets = {
            "Summer": (2.5, 0.17, 1.1),
            "Spring": (-2.0, 0.26, 0.85),
            "Monsoon": (-5.5, 0.42, 0.55),
            "Autumn": (-4.5, 0.31, 0.80),
            "Winter": (-9.5, 0.24, 0.70),
        }
        seasons = []
        for w in windows:
            if w["start"] > today_iso:
                seasons.append(
                    {
                        "season": w["season"],
                        "lst": None,
                        "rural_lst": None,
                        "uhi_intensity": None,
                        "ndvi": None,
                        "scene_count": 0,
                        "start": w["start"],
                        "end": w["end"],
                    }
                )
                continue

            off, ndvi_v, uhi_scale = offsets.get(w["season"], (0.0, 0.22, 0.9))
            r_lst = round(rural_lst + off + float(rng.uniform(-0.6, 0.6)), 2)
            u_lst = round(r_lst + day_uhi * uhi_scale, 2)
            seasons.append(
                {
                    "season": w["season"],
                    "lst": u_lst,
                    "rural_lst": r_lst,
                    "uhi_intensity": round(u_lst - r_lst, 2),
                    "ndvi": round(ndvi_v + float(rng.uniform(-0.03, 0.03)), 3),
                    "scene_count": int(rng.integers(3, 12)),
                    "start": w["start"],
                    "end": w["end"],
                }
            )

        return {
            "city": city_info["city"],
            "year": year,
            "climate_regime": regime,
            "seasons": seasons,
            "provenance_mode": "fallback_demo",
        }

    def inspect_point(
        self,
        city_info: dict,
        lat: float,
        lng: float,
        context: Optional[dict] = None,
    ) -> dict:
        if context is None:
            base = self.analyze_city(city_info, resolve_names=False)
            meta = {
                "lat": base["lat"],
                "lng": base["lng"],
                "bbox": base["bbox"],
                "rural_lst": base["rural_lst"],
                "urban_lst": base["urban_lst"],
                "hotspots": base["hotspots"],
                "decade_delta_c": base["tile_vis"]["decade_delta_c"],
            }
        else:
            meta = context

        vals = _evaluate_field_at_point(meta, lat, lng, period="after")
        rural_lst = float(meta["rural_lst"])
        lst_v = round(float(vals["lst"]), 2)
        anom = round(lst_v - rural_lst, 2)
        tier, tier_label = classify_severity_tier(anom)
        ndvi_v = round(float(vals["ndvi"]), 3)
        alb_v = round(float(vals["albedo"]), 3)
        ndbi_v = round(float(vals["ndbi"]), 3)
        pop_d = float(vals["pop_density"])

        if ndvi_v > 0.38:
            zone, lc_class = "Parks", "Tree cover"
        elif ndbi_v > 0.14:
            zone, lc_class = "CBD", "Built-up"
        elif ndbi_v > 0.04:
            zone, lc_class = "Residential", "Built-up"
        else:
            zone, lc_class = "Suburban", "Grassland"

        loc = reverse_geocode(lat, lng) or f"{zone} ({lat:.3f}, {lng:.3f})"
        return {
            "lat": round(lat, 5),
            "lng": round(lng, 5),
            "location": loc,
            "lst": lst_v,
            "lst_anomaly": anom,
            "severity_tier": tier,
            "severity_label": tier_label,
            "ndvi": ndvi_v,
            "ndbi": ndbi_v,
            "mndwi": round(-ndbi_v * 0.4, 3),
            "albedo": alb_v,
            "emissivity": 0.982,
            "land_cover_class": lc_class,
            "zone": zone,
            "elevation_m": None,
            "building_height_m": round(max(2.5, 22.0 * vals["urban_dome"]), 1),
            "pop_density_km2": pop_d,
            "data_mode": "fallback_demo",
            "explanation": explain_hotspot(zone, lst_v, rural_lst, ndvi_v, ndbi_v, alb_v, pop_d),
        }
