"""Live ambient weather, NOAA Rothfusz Heat Index, and 7-day forecast via Open-Meteo."""
from __future__ import annotations

import asyncio
import threading
from typing import Optional
import weakref

import httpx

from app.cache import get_cache, make_key
from app.config import get_settings

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

_clients_lock = threading.Lock()
_clients_by_loop: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = weakref.WeakKeyDictionary()


def _get_http_client() -> httpx.AsyncClient:
    """Return a loop-scoped AsyncClient (avoids cross-loop errors in pytest)."""
    loop = asyncio.get_running_loop()
    with _clients_lock:
        client = _clients_by_loop.get(loop)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(timeout=8.0)
            _clients_by_loop[loop] = client
        return client


async def close_weather_clients() -> None:
    """Close and remove the Open-Meteo AsyncClient for the current event loop."""
    loop = asyncio.get_running_loop()
    with _clients_lock:
        client = _clients_by_loop.pop(loop, None)
    if client is not None and not client.is_closed:
        await client.aclose()


def compute_rothfusz_heat_index_c(temp_c: float, rh_pct: float) -> float:
    """Compute NOAA National Weather Service Heat Index in Celsius."""
    rh = max(0.0, min(100.0, float(rh_pct)))
    t_f = float(temp_c) * 9.0 / 5.0 + 32.0

    # Steadman simple approximation first
    hi_f = 0.5 * (t_f + 61.0 + ((t_f - 68.0) * 1.2) + (rh * 0.094))
    if (hi_f + t_f) * 0.5 >= 80.0:
        hi_f = (
            -42.379
            + 2.04901523 * t_f
            + 10.14333127 * rh
            - 0.22475541 * t_f * rh
            - 0.00683783 * (t_f ** 2)
            - 0.05481717 * (rh ** 2)
            + 0.00122874 * (t_f ** 2) * rh
            + 0.00085282 * t_f * (rh ** 2)
            - 0.00000199 * (t_f ** 2) * (rh ** 2)
        )
        if rh < 13.0 and 80.0 <= t_f <= 112.0:
            adj = ((13.0 - rh) / 4.0) * ((17.0 - abs(t_f - 95.0)) / 17.0) ** 0.5
            hi_f -= adj
        elif rh > 85.0 and 80.0 <= t_f <= 87.0:
            adj = ((rh - 85.0) / 10.0) * ((87.0 - t_f) / 5.0)
            hi_f += adj

    return round((hi_f - 32.0) * 5.0 / 9.0, 2)


def classify_heat_stress(heat_index_c: float) -> str:
    """Classify NWS/NIHHIS heat advisory category from Heat Index (°C)."""
    if heat_index_c >= 51.0:
        return "Extreme Danger"
    if heat_index_c >= 39.0:
        return "Danger"
    if heat_index_c >= 32.0:
        return "Extreme Caution"
    if heat_index_c >= 27.0:
        return "Caution"
    return "Normal"


async def fetch_weather(
    lat: float,
    lng: float,
    urban_lst: Optional[float] = None,
) -> dict:
    """Fetch live Open-Meteo ambient weather & 7-day forecast with 30m SQLite cache."""
    cache = get_cache()
    settings = get_settings()
    lat_r = round(float(lat), 2)
    lng_r = round(float(lng), 2)
    key = make_key("open_meteo", lat_r, lng_r)

    payload = cache.get("weather", key)
    if payload is None:
        params = {
            "latitude": lat_r,
            "longitude": lng_r,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,apparent_temperature_max",
            "timezone": "auto",
            "forecast_days": 7,
        }
        try:
            client = _get_http_client()
            resp = await client.get(OPEN_METEO_URL, params=params)
            resp.raise_for_status()
            raw = resp.json()

            cur = raw.get("current", {})
            daily = raw.get("daily", {})

            air_temp = cur.get("temperature_2m")
            rh = cur.get("relative_humidity_2m")
            apparent = cur.get("apparent_temperature")
            wind = cur.get("wind_speed_10m")

            if air_temp is not None and rh is not None:
                hi_c = compute_rothfusz_heat_index_c(float(air_temp), float(rh))
                stress = classify_heat_stress(hi_c)
            else:
                hi_c = None
                stress = "Unknown"

            dates = daily.get("time") or []
            tmax = daily.get("temperature_2m_max") or []
            tmin = daily.get("temperature_2m_min") or []
            appmax = daily.get("apparent_temperature_max") or []
            forecast = []
            for i, d in enumerate(dates):
                if i >= len(tmax) or i >= len(tmin):
                    break
                hi = tmax[i]
                lo = tmin[i]
                if hi is None or lo is None:
                    continue
                ap = appmax[i] if i < len(appmax) else None
                forecast.append(
                    {
                        "date": str(d),
                        "temp_max_c": round(float(hi), 1),
                        "temp_min_c": round(float(lo), 1),
                        "apparent_max_c": round(float(ap if ap is not None else hi), 1),
                    }
                )

            payload = {
                "available": air_temp is not None,
                "source": "Open-Meteo",
                "air_temp_c": round(float(air_temp), 1) if air_temp is not None else None,
                "apparent_temp_c": round(float(apparent), 1) if apparent is not None else None,
                "heat_index_c": round(float(hi_c), 1) if hi_c is not None else None,
                "relative_humidity_pct": round(float(rh), 1) if rh is not None else None,
                "wind_speed_kmh": round(float(wind), 1) if wind is not None else None,
                "heat_stress_level": stress,
                "timezone": raw.get("timezone"),
                "forecast_7d": forecast,
            }
            cache.set("weather", key, payload, settings.weather_ttl_s)
        except Exception:
            payload = {
                "available": False,
                "source": "Open-Meteo (unavailable)",
                "air_temp_c": None,
                "apparent_temp_c": None,
                "heat_index_c": None,
                "relative_humidity_pct": None,
                "wind_speed_kmh": None,
                "heat_stress_level": "Unknown",
                "timezone": None,
                "forecast_7d": [],
            }

    result = dict(payload)
    if urban_lst is not None and result.get("air_temp_c") is not None:
        result["surface_minus_air_c"] = round(float(urban_lst) - float(result["air_temp_c"]), 2)
    else:
        result["surface_minus_air_c"] = None
    return result
