"""Core UHI analysis, SSE streaming, trends, seasons, comparison, pixel inspect, and fallback tiles."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from app.cache import get_cache, make_key
from app.config import get_settings
from app.schemas import (
    AnalysisResponse,
    CompareResponse,
    InspectResponse,
    SeasonalResponse,
    TrendResponse,
)
from app.services.geocoding import get_city_bbox, slugify_city
from app.services.mitigation_engine import get_mitigation_strategies
from app.services.satellite import get_satellite_provider
from app.services.satellite.fallback_provider import FallbackSatelliteProvider, render_fallback_tile_png
from app.services.weather import fetch_weather

router = APIRouter(tags=["analysis"])


def _store_tile_meta(result: dict) -> None:
    """Persist compact spatial metadata for fast fallback PNG tile rendering & /api/inspect."""
    slug = result.get("city_slug") or slugify_city(result["city"])
    tile_meta = {
        "lat": result["lat"],
        "lng": result["lng"],
        "bbox": result["bbox"],
        "urban_lst": result["urban_lst"],
        "rural_lst": result["rural_lst"],
        "hotspots": result["hotspots"],
        "lst_min": result["tile_vis"]["lst_min"],
        "lst_max": result["tile_vis"]["lst_max"],
        "decade_delta_c": result["tile_vis"]["decade_delta_c"],
    }
    get_cache().set("tile_meta", slug, tile_meta, get_settings().satellite_ttl_s)


async def run_full_analysis(city: str, force_refresh: bool = False) -> dict:
    """Execute or return cached end-to-end UHI + Weather + Mitigation analysis for a city."""
    clean = city.strip()
    if not clean:
        raise HTTPException(status_code=400, detail="city parameter is required")

    settings = get_settings()
    cache = get_cache()
    provider = get_satellite_provider()
    cache_key = make_key("analyze_v2", clean.lower(), provider.mode)

    if not force_refresh:
        cached = cache.get("satellite", cache_key)
        if cached is not None:
            _store_tile_meta(cached)
            return cached

    city_info = await asyncio.to_thread(get_city_bbox, clean)
    if not city_info:
        raise HTTPException(status_code=404, detail=f"City '{clean}' not found")

    # Run EO computation and live weather lookup concurrently
    eo_task = asyncio.to_thread(provider.analyze_city, city_info)
    wx_task = fetch_weather(city_info["lat"], city_info["lng"])
    sat_data, weather = await asyncio.gather(eo_task, wx_task)

    if weather.get("air_temp_c") is not None:
        weather["surface_minus_air_c"] = round(float(sat_data["urban_lst"]) - float(weather["air_temp_c"]), 2)

    pop_exp = sat_data.get("population_exposure") or {}
    mitigation = get_mitigation_strategies(
        sat_data["uhi_intensity"],
        avg_ndvi=sat_data["avg_ndvi"],
        avg_albedo=sat_data["avg_albedo"],
        exposed_pct=float(pop_exp.get("exposed_pct") or 15.0),
    )

    payload = {
        **sat_data,
        "weather": weather,
        "mitigation": mitigation,
    }
    cache.set("satellite", cache_key, payload, settings.satellite_ttl_s)
    _store_tile_meta(payload)
    return payload


@router.get("/api/analyze", response_model=AnalysisResponse)
async def analyze_city_endpoint(
    city: str = Query(..., min_length=1, max_length=160),
    force_refresh: bool = Query(False),
):
    """Run complete UHI analysis (satellite + diurnal + population + weather + mitigation)."""
    return await run_full_analysis(city, force_refresh=force_refresh)


@router.get("/api/analyze/stream")
async def analyze_city_stream(city: str = Query(..., min_length=1, max_length=160)):
    """Server-Sent Events endpoint streaming real analysis pipeline stages."""
    clean = city.strip()
    if not clean:
        raise HTTPException(status_code=400, detail="city parameter is required")

    async def event_stream():
        def _sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"

        try:
            settings = get_settings()
            cache = get_cache()
            provider = get_satellite_provider()
            cache_key = make_key("analyze_v2", clean.lower(), provider.mode)

            cached = cache.get("satellite", cache_key)
            if cached is not None:
                _store_tile_meta(cached)
                yield _sse("progress", {"stage": "cache", "percent": 95, "message": "Loaded verified analysis from cache..."})
                yield _sse("complete", cached)
                return

            yield _sse("progress", {"stage": "geocoding", "percent": 15, "message": f"Resolving geodesic boundary for {clean}..."})
            city_info = await asyncio.to_thread(get_city_bbox, clean)
            if not city_info:
                yield _sse("error", {"error": f"City '{clean}' not found", "code": 404})
                return

            yield _sse("progress", {"stage": "satellite", "percent": 45, "message": "Processing Landsat 8+9 C2 L2, WorldCover, MODIS & GHSL layers..."})
            eo_task = asyncio.to_thread(provider.analyze_city, city_info)
            wx_task = fetch_weather(city_info["lat"], city_info["lng"])
            sat_data, weather = await asyncio.gather(eo_task, wx_task)

            yield _sse("progress", {"stage": "weather", "percent": 75, "message": "Integrating Open-Meteo Heat Index & population exposure..."})
            if weather.get("air_temp_c") is not None:
                weather["surface_minus_air_c"] = round(float(sat_data["urban_lst"]) - float(weather["air_temp_c"]), 2)

            pop_exp = sat_data.get("population_exposure") or {}
            mitigation = get_mitigation_strategies(
                sat_data["uhi_intensity"],
                avg_ndvi=sat_data["avg_ndvi"],
                avg_albedo=sat_data["avg_albedo"],
                exposed_pct=float(pop_exp.get("exposed_pct") or 15.0),
            )
            payload = {**sat_data, "weather": weather, "mitigation": mitigation}
            cache.set("satellite", cache_key, payload, settings.satellite_ttl_s)
            _store_tile_meta(payload)

            yield _sse("progress", {"stage": "complete", "percent": 100, "message": "Thermal intelligence ready."})
            yield _sse("complete", payload)
        except Exception as exc:
            yield _sse("error", {"error": str(exc), "code": 500})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/inspect", response_model=InspectResponse)
async def inspect_pixel(
    city: str = Query(..., min_length=1, max_length=160),
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
):
    """Inspect 30m surface temperature, spectral indices, and land cover at clicked coordinates."""
    city_info = await asyncio.to_thread(get_city_bbox, city.strip())
    if not city_info:
        raise HTTPException(status_code=404, detail=f"City '{city}' not found")

    provider = get_satellite_provider()
    slug = slugify_city(city_info["city"])
    tile_meta = get_cache().get("tile_meta", slug)

    if isinstance(provider, FallbackSatelliteProvider):
        return await asyncio.to_thread(provider.inspect_point, city_info, lat, lng, tile_meta)

    rural_baseline = float(tile_meta["rural_lst"]) if tile_meta else 34.0
    return await asyncio.to_thread(provider.inspect_point, city_info, lat, lng, rural_baseline)


@router.get("/api/trend", response_model=TrendResponse)
async def historical_trend(city: str = Query(..., min_length=1, max_length=160)):
    """Return real multi-year Urban / Suburban / Green Belt LST trend (2015–present)."""
    clean = city.strip()
    provider = get_satellite_provider()
    cache = get_cache()
    settings = get_settings()
    key = make_key("trend_v2", clean.lower(), provider.mode)

    cached = cache.get("trend", key)
    if cached is not None:
        return cached

    city_info = await asyncio.to_thread(get_city_bbox, clean)
    if not city_info:
        raise HTTPException(status_code=404, detail=f"City '{clean}' not found")

    res = await asyncio.to_thread(provider.get_historical_trend, city_info)
    cache.set("trend", key, res, settings.trend_ttl_s)
    return res


@router.get("/api/seasonal", response_model=SeasonalResponse)
async def seasonal_comparison(
    city: str = Query(..., min_length=1, max_length=160),
    year: int = Query(2024, ge=2015, le=datetime.now(timezone.utc).year),
):
    """Return hemisphere/climate-aware seasonal LST, rural SUHI, and NDVI comparison."""
    clean = city.strip()
    provider = get_satellite_provider()
    cache = get_cache()
    settings = get_settings()
    key = make_key("seasonal_v2", clean.lower(), year, provider.mode)

    cached = cache.get("seasonal", key)
    if cached is not None:
        return cached

    city_info = await asyncio.to_thread(get_city_bbox, clean)
    if not city_info:
        raise HTTPException(status_code=404, detail=f"City '{clean}' not found")

    res = await asyncio.to_thread(provider.get_seasonal_data, city_info, year)
    cache.set("seasonal", key, res, settings.seasonal_ttl_s)
    return res


@router.get("/api/compare", response_model=CompareResponse)
async def compare_cities(
    city1: str = Query(..., min_length=1, max_length=160),
    city2: str = Query(..., min_length=1, max_length=160),
):
    """Compare full UHI intelligence for two cities concurrently."""
    data1, data2 = await asyncio.gather(
        run_full_analysis(city1),
        run_full_analysis(city2),
    )
    return {"city1": data1, "city2": data2}


@router.get("/api/tiles/fallback/{city_key}/{layer}/{z}/{x}/{y}.png")
async def fallback_tile(
    city_key: str,
    layer: str,
    z: int,
    x: int,
    y: int,
):
    """Render deterministic RGBA PNG slippy tiles when running in fallback_demo mode."""
    allowed = {"lst", "severity", "ndvi", "albedo", "night_lst", "vulnerability", "before", "after"}
    if layer not in allowed:
        raise HTTPException(status_code=404, detail="Unknown tile layer")
    if z < 0 or z > 18:
        raise HTTPException(status_code=400, detail="Zoom out of range")

    meta = get_cache().get("tile_meta", city_key)
    if meta is None:
        city_info = await asyncio.to_thread(get_city_bbox, city_key.replace("-", " "))
        if not city_info:
            raise HTTPException(status_code=404, detail="Tile context not found")
        base = await asyncio.to_thread(FallbackSatelliteProvider().analyze_city, city_info, False)
        _store_tile_meta(base)
        meta = get_cache().get("tile_meta", base["city_slug"])

    png_bytes = await asyncio.to_thread(render_fallback_tile_png, meta, layer, z, x, y)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )
