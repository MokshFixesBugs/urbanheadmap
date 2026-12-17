"""Core UHI analysis, SSE streaming, trends, seasons, comparison, pixel inspect, and fallback tiles."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
import re
import threading
from typing import Awaitable, Callable, Optional
import weakref

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse

from app.cache import get_cache, make_key
from app.config import get_settings
from app.limiter import limiter
from app.schemas import (
    AnalysisResponse,
    CompareResponse,
    InspectResponse,
    SeasonalResponse,
    TrendResponse,
)
from app.services.geocoding import GeocodingUnavailableError, get_city_bbox, slugify_city
from app.services.mitigation_engine import get_mitigation_strategies
from app.services.satellite import get_satellite_provider
from app.services.satellite.fallback_provider import FallbackSatelliteProvider, render_fallback_tile_png
from app.services.weather import fetch_weather

logger = logging.getLogger("uhi.analysis")
router = APIRouter(tags=["analysis"])

_CITY_KEY_RE = re.compile(r"^[a-z0-9-]{1,64}$")
_TILE_RECOVERY_LOCKS_GUARD = threading.Lock()
_TILE_RECOVERY_LOCKS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[str, asyncio.Lock]
] = weakref.WeakKeyDictionary()


async def _get_tile_recovery_lock(city_key: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    with _TILE_RECOVERY_LOCKS_GUARD:
        loop_locks = _TILE_RECOVERY_LOCKS.get(loop)
        if loop_locks is None:
            loop_locks = {}
            _TILE_RECOVERY_LOCKS[loop] = loop_locks
        lock = loop_locks.get(city_key)
        if lock is None:
            lock = asyncio.Lock()
            loop_locks[city_key] = lock
        return lock


def _require_city(city: str) -> str:
    clean = city.strip()
    if not clean:
        raise HTTPException(status_code=400, detail="city parameter is required")
    return clean


def _store_tile_meta(result: dict, extra_slug: Optional[str] = None) -> None:
    """Persist compact spatial metadata for fast fallback PNG tile rendering & /api/inspect."""
    slug = result.get("city_slug") or slugify_city(result["city"])
    tile_vis = result.get("tile_vis") or {}
    tile_meta = {
        "lat": result["lat"],
        "lng": result["lng"],
        "bbox": result["bbox"],
        "urban_lst": result["urban_lst"],
        "rural_lst": result["rural_lst"],
        "hotspots": result["hotspots"],
        "lst_min": tile_vis["lst_min"],
        "lst_max": tile_vis["lst_max"],
        "night_min": tile_vis.get("night_min"),
        "night_max": tile_vis.get("night_max"),
        "decade_delta_c": tile_vis["decade_delta_c"],
    }
    cache = get_cache()
    ttl = get_settings().satellite_ttl_s
    cache.set("tile_meta", slug, tile_meta, ttl)
    if extra_slug and extra_slug != slug:
        cache.set("tile_meta", extra_slug, tile_meta, ttl)


def _apply_surface_minus_air(weather: dict, urban_lst: float) -> dict:
    updated = dict(weather)
    if updated.get("air_temp_c") is not None:
        updated["surface_minus_air_c"] = round(float(urban_lst) - float(updated["air_temp_c"]), 2)
    else:
        updated["surface_minus_air_c"] = None
    return updated


async def _run_analysis_pipeline(
    city: str,
    force_refresh: bool = False,
    on_progress: Optional[Callable[[dict], Awaitable[None]]] = None,
) -> dict:
    """Shared end-to-end UHI + Weather + Mitigation pipeline with decoupled tile & weather caches."""
    clean = _require_city(city)
    settings = get_settings()
    cache = get_cache()
    provider = get_satellite_provider()
    cache_key = make_key("analyze_v4", clean.lower(), provider.mode)

    if not force_refresh:
        cached = cache.get("satellite", cache_key)
        if cached is not None:
            _store_tile_meta(cached)
            if on_progress is not None:
                await on_progress({"stage": "cache", "percent": 95, "message": "Loaded verified analysis from cache..."})

            tile_urls = cached.get("tile_urls") or {}
            if provider.mode == "live_gee":
                prov = cached.get("provenance") or {}
                tvis = cached.get("tile_vis") or {}
                max_cc = int(prov.get("max_cloud_cover") if prov.get("max_cloud_cover") is not None else 35)
                tile_key = make_key(
                    "gee_tiles_v1",
                    cached["city_slug"],
                    prov["date_start"],
                    prov["date_end"],
                    max_cc,
                )
                tile_urls = cache.get("gee_tiles", tile_key)
                if tile_urls is None:
                    city_info = {
                        "city": cached["city"],
                        "lat": cached["lat"],
                        "lng": cached["lng"],
                        "bbox": cached["bbox"],
                        "city_area_km2": prov.get("city_area_km2", 400.0),
                    }
                    tile_urls = await asyncio.to_thread(
                        provider.mint_tile_urls,
                        city_info,
                        tvis["lst_min"],
                        tvis["lst_max"],
                        cached["rural_lst"],
                        prov["date_start"],
                        prov["date_end"],
                        max_cc,
                    )
                    cache.set("gee_tiles", tile_key, tile_urls, settings.gee_tile_ttl_s)

            weather = await fetch_weather(cached["lat"], cached["lng"], urban_lst=cached["urban_lst"])
            weather = _apply_surface_minus_air(weather, cached["urban_lst"])
            return {**cached, "tile_urls": tile_urls, "weather": weather}

    if on_progress is not None:
        await on_progress({"stage": "geocoding", "percent": 15, "message": f"Resolving geodesic boundary for {clean}..."})

    city_info = await asyncio.to_thread(get_city_bbox, clean)
    if not city_info:
        raise HTTPException(status_code=404, detail=f"City '{clean}' not found")

    if on_progress is not None:
        await on_progress({"stage": "satellite", "percent": 45, "message": "Processing Landsat 8+9 C2 L2, WorldCover, MODIS & GHSL layers..."})

    eo_task = asyncio.to_thread(provider.analyze_city, city_info)
    wx_task = fetch_weather(city_info["lat"], city_info["lng"])
    sat_data, weather = await asyncio.gather(eo_task, wx_task)

    if on_progress is not None:
        await on_progress({"stage": "weather", "percent": 75, "message": "Integrating Open-Meteo Heat Index & population exposure..."})

    weather = _apply_surface_minus_air(weather, sat_data["urban_lst"])

    pop_exp = sat_data.get("population_exposure") or {}
    exposed_pct = float(pop_exp["exposed_pct"]) if pop_exp.get("exposed_pct") is not None else 15.0
    mitigation = get_mitigation_strategies(
        sat_data["uhi_intensity"],
        avg_ndvi=sat_data["avg_ndvi"],
        avg_albedo=sat_data["avg_albedo"],
        exposed_pct=exposed_pct,
    )

    eo_mitigation_payload = {**sat_data, "mitigation": mitigation}
    tile_urls = sat_data.get("tile_urls") or {}
    if provider.mode == "live_gee":
        prov = sat_data.get("provenance") or {}
        max_cc = int(prov.get("max_cloud_cover") if prov.get("max_cloud_cover") is not None else 35)
        tile_key = make_key(
            "gee_tiles_v1",
            sat_data["city_slug"],
            prov["date_start"],
            prov["date_end"],
            max_cc,
        )
        cache.set("gee_tiles", tile_key, tile_urls, settings.gee_tile_ttl_s)
        cache.set("satellite", cache_key, {**eo_mitigation_payload, "tile_urls": {}}, settings.satellite_ttl_s)
    else:
        cache.set("satellite", cache_key, eo_mitigation_payload, settings.satellite_ttl_s)

    payload = {**eo_mitigation_payload, "tile_urls": tile_urls, "weather": weather}
    _store_tile_meta(payload)

    if on_progress is not None:
        await on_progress({"stage": "complete", "percent": 100, "message": "Thermal intelligence ready."})

    return payload


async def run_full_analysis(city: str, force_refresh: bool = False) -> dict:
    """Execute or return cached end-to-end UHI + Weather + Mitigation analysis for a city."""
    try:
        return await _run_analysis_pipeline(city, force_refresh=force_refresh)
    except GeocodingUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/api/analyze", response_model=AnalysisResponse)
@limiter.limit("20/minute")
async def analyze_city_endpoint(
    request: Request,
    city: str = Query(..., min_length=1, max_length=160),
    force_refresh: bool = Query(False),
):
    """Run complete UHI analysis (satellite + diurnal + population + weather + mitigation)."""
    return await run_full_analysis(city, force_refresh=force_refresh)


@router.get("/api/analyze/stream")
@limiter.limit("20/minute")
async def analyze_city_stream(
    request: Request,
    city: str = Query(..., min_length=1, max_length=160),
    force_refresh: bool = Query(False),
):
    """Server-Sent Events endpoint streaming real analysis pipeline stages."""
    clean = _require_city(city)

    async def event_stream():
        queue: asyncio.Queue[str] = asyncio.Queue()

        def _sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data, default=str, allow_nan=False)}\n\n"

        async def _emit_progress(progress_data: dict) -> None:
            await queue.put(_sse("progress", progress_data))

        async def _worker() -> None:
            try:
                payload = await _run_analysis_pipeline(
                    clean, force_refresh=force_refresh, on_progress=_emit_progress
                )
                validated = AnalysisResponse.model_validate(payload).model_dump()
                await queue.put(_sse("complete", validated))
            except HTTPException as exc:
                await queue.put(_sse("error", {"error": str(exc.detail), "code": exc.status_code}))
            except GeocodingUnavailableError as exc:
                await queue.put(_sse("error", {"error": str(exc), "code": 503}))
            except Exception as exc:
                logger.exception("SSE analysis stream failed for city=%s: %s", clean, exc)
                await queue.put(_sse("error", {"error": "Analysis failed due to an internal error.", "code": 500}))
            finally:
                await queue.put("")

        task = asyncio.create_task(_worker())
        try:
            while True:
                chunk = await queue.get()
                if chunk == "":
                    break
                yield chunk
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/inspect", response_model=InspectResponse)
@limiter.limit("60/minute")
async def inspect_pixel(
    request: Request,
    city: str = Query(..., min_length=1, max_length=160),
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
):
    """Inspect 30m surface temperature, spectral indices, and land cover at clicked coordinates."""
    clean = _require_city(city)
    try:
        city_info = await asyncio.to_thread(get_city_bbox, clean)
    except GeocodingUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not city_info:
        raise HTTPException(status_code=404, detail=f"City '{clean}' not found")

    provider = get_satellite_provider()
    slug = slugify_city(city_info["city"])
    tile_meta = get_cache().get("tile_meta", slug)
    return await asyncio.to_thread(provider.inspect_point, city_info, lat, lng, tile_meta)


async def run_historical_trend(city: str) -> dict:
    """Return cached or freshly computed multi-year Urban / Suburban / Green Belt LST trend."""
    clean = _require_city(city)
    provider = get_satellite_provider()
    cache = get_cache()
    settings = get_settings()
    key = make_key("trend_v2", clean.lower(), provider.mode)

    cached = cache.get("trend", key)
    if cached is not None:
        return cached

    try:
        city_info = await asyncio.to_thread(get_city_bbox, clean)
    except GeocodingUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not city_info:
        raise HTTPException(status_code=404, detail=f"City '{clean}' not found")

    res = await asyncio.to_thread(provider.get_historical_trend, city_info)
    cache.set("trend", key, res, settings.trend_ttl_s)
    return res


@router.get("/api/trend", response_model=TrendResponse)
@limiter.limit("20/minute")
async def historical_trend(
    request: Request,
    city: str = Query(..., min_length=1, max_length=160),
):
    """Return real multi-year Urban / Suburban / Green Belt LST trend (2015–present)."""
    return await run_historical_trend(city)


async def run_seasonal_comparison(city: str, year: int = 2024) -> dict:
    """Return cached or freshly computed hemisphere/climate-aware seasonal comparison."""
    current_year = datetime.now(timezone.utc).year
    if year > current_year:
        raise HTTPException(
            status_code=422,
            detail=f"year must be less than or equal to {current_year}",
        )

    clean = _require_city(city)
    provider = get_satellite_provider()
    cache = get_cache()
    settings = get_settings()
    key = make_key("seasonal_v2", clean.lower(), year, provider.mode)

    cached = cache.get("seasonal", key)
    if cached is not None:
        return cached

    try:
        city_info = await asyncio.to_thread(get_city_bbox, clean)
    except GeocodingUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not city_info:
        raise HTTPException(status_code=404, detail=f"City '{clean}' not found")

    res = await asyncio.to_thread(provider.get_seasonal_data, city_info, year)
    cache.set("seasonal", key, res, settings.seasonal_ttl_s)
    return res


@router.get("/api/seasonal", response_model=SeasonalResponse)
@limiter.limit("20/minute")
async def seasonal_comparison(
    request: Request,
    city: str = Query(..., min_length=1, max_length=160),
    year: int = Query(2024, ge=2015),
):
    """Return hemisphere/climate-aware seasonal LST, rural SUHI, and NDVI comparison."""
    return await run_seasonal_comparison(city, year)


@router.get("/api/compare", response_model=CompareResponse)
@limiter.limit("20/minute")
async def compare_cities(
    request: Request,
    city1: str = Query(..., min_length=1, max_length=160),
    city2: str = Query(..., min_length=1, max_length=160),
):
    """Compare full UHI intelligence for two cities concurrently."""
    clean1 = _require_city(city1)
    clean2 = _require_city(city2)
    data1, data2 = await asyncio.gather(
        run_full_analysis(clean1),
        run_full_analysis(clean2),
    )
    return {"city1": data1, "city2": data2}


@router.get("/api/tiles/fallback/{city_key}/{layer}/{z}/{x}/{y}.png")
@limiter.exempt
async def fallback_tile(
    request: Request,
    city_key: str,
    layer: str,
    z: int,
    x: int,
    y: int,
):
    """Render deterministic RGBA PNG slippy tiles when running in fallback_demo mode."""
    if get_settings().data_mode == "gee":
        raise HTTPException(status_code=404, detail="Fallback tiles disabled in live GEE mode")

    if not _CITY_KEY_RE.fullmatch(city_key):
        raise HTTPException(status_code=400, detail="Invalid city_key")

    allowed = {"lst", "severity", "ndvi", "albedo", "night_lst", "vulnerability", "before", "after"}
    if layer not in allowed:
        raise HTTPException(status_code=404, detail="Unknown tile layer")
    if z < 0 or z > 18:
        raise HTTPException(status_code=400, detail="Zoom out of range")
    max_coord = 1 << z
    if x < 0 or x >= max_coord or y < 0 or y >= max_coord:
        raise HTTPException(status_code=400, detail="Tile coordinates out of range")

    cache = get_cache()
    meta = cache.get("tile_meta", city_key)
    if meta is None:
        lock = await _get_tile_recovery_lock(city_key)
        async with lock:
            meta = cache.get("tile_meta", city_key)
            if meta is None:
                try:
                    city_info = await asyncio.to_thread(get_city_bbox, city_key.replace("-", " "))
                except GeocodingUnavailableError as exc:
                    raise HTTPException(status_code=503, detail=str(exc)) from exc
                if not city_info:
                    raise HTTPException(status_code=404, detail="Tile context not found")
                base = await asyncio.to_thread(FallbackSatelliteProvider().analyze_city, city_info, False)
                _store_tile_meta(base, extra_slug=city_key)
                meta = cache.get("tile_meta", city_key) or cache.get("tile_meta", base["city_slug"])

    png_bytes = await asyncio.to_thread(render_fallback_tile_png, meta, layer, z, x, y)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )
