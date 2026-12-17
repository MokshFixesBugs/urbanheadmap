"""Rate-limited, SQLite-cached Nominatim geocoding with geodesic bbox clamping."""
from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from typing import Optional
import unicodedata

from geopy.exc import GeocoderServiceError, GeocoderTimedOut
from geopy.geocoders import Nominatim

from app.cache import get_cache, make_key
from app.config import get_settings

_USER_AGENT = "UrbanHeatGuard/2.0 (https://github.com/mokshfixesbugs/urbanheadmap)"
_MIN_INTERVAL_S = 1.05
_rate_lock = threading.Lock()
_last_request_ts = 0.0


class GeocodingUnavailableError(RuntimeError):
    """Raised when Nominatim is unreachable/timed out and no curated fallback exists."""


_CURATED_CITIES = [
    {"name": "Chennai", "display_name": "Chennai, Tamil Nadu, India", "lat": 13.0827, "lng": 80.2707, "country": "India", "type": "city"},
    {"name": "Mumbai", "display_name": "Mumbai, Maharashtra, India", "lat": 19.0760, "lng": 72.8777, "country": "India", "type": "city"},
    {"name": "Delhi", "display_name": "Delhi, India", "lat": 28.6139, "lng": 77.2090, "country": "India", "type": "city"},
    {"name": "Bengaluru", "display_name": "Bengaluru, Karnataka, India", "lat": 12.9716, "lng": 77.5946, "country": "India", "type": "city"},
    {"name": "Hyderabad", "display_name": "Hyderabad, Telangana, India", "lat": 17.3850, "lng": 78.4867, "country": "India", "type": "city"},
    {"name": "Kolkata", "display_name": "Kolkata, West Bengal, India", "lat": 22.5726, "lng": 88.3639, "country": "India", "type": "city"},
    {"name": "Ahmedabad", "display_name": "Ahmedabad, Gujarat, India", "lat": 23.0225, "lng": 72.5714, "country": "India", "type": "city"},
    {"name": "Pune", "display_name": "Pune, Maharashtra, India", "lat": 18.5204, "lng": 73.8567, "country": "India", "type": "city"},
    {"name": "Jaipur", "display_name": "Jaipur, Rajasthan, India", "lat": 26.9124, "lng": 75.7873, "country": "India", "type": "city"},
    {"name": "Phoenix", "display_name": "Phoenix, Maricopa County, Arizona, United States", "lat": 33.4484, "lng": -112.0740, "country": "United States", "type": "city"},
    {"name": "New York", "display_name": "New York, United States", "lat": 40.7128, "lng": -74.0060, "country": "United States", "type": "city"},
    {"name": "Los Angeles", "display_name": "Los Angeles, California, United States", "lat": 34.0522, "lng": -118.2437, "country": "United States", "type": "city"},
    {"name": "London", "display_name": "London, Greater London, United Kingdom", "lat": 51.5074, "lng": -0.1278, "country": "United Kingdom", "type": "city"},
    {"name": "Paris", "display_name": "Paris, Ile-de-France, France", "lat": 48.8566, "lng": 2.3522, "country": "France", "type": "city"},
    {"name": "Tokyo", "display_name": "Tokyo, Japan", "lat": 35.6762, "lng": 139.6503, "country": "Japan", "type": "city"},
    {"name": "Singapore", "display_name": "Singapore", "lat": 1.3521, "lng": 103.8198, "country": "Singapore", "type": "city"},
    {"name": "Dubai", "display_name": "Dubai, United Arab Emirates", "lat": 25.2048, "lng": 55.2708, "country": "United Arab Emirates", "type": "city"},
    {"name": "Sydney", "display_name": "Sydney, New South Wales, Australia", "lat": -33.8688, "lng": 151.2093, "country": "Australia", "type": "city"},
    {"name": "Cairo", "display_name": "Cairo, Egypt", "lat": 30.0444, "lng": 31.2357, "country": "Egypt", "type": "city"},
    {"name": "Sao Paulo", "display_name": "Sao Paulo, Brazil", "lat": -23.5505, "lng": -46.6333, "country": "Brazil", "type": "city"},
]


def _wait_rate_limit() -> None:
    """Enforce Nominatim max ~1 req/s across concurrent threads."""
    global _last_request_ts
    with _rate_lock:
        now = time.monotonic()
        elapsed = now - _last_request_ts
        if elapsed < _MIN_INTERVAL_S:
            time.sleep(_MIN_INTERVAL_S - elapsed)
        _last_request_ts = time.monotonic()


def slugify_city(city: str) -> str:
    """Create a collision-free URL/cache-safe slug (<=64 chars) for any city name."""
    clean = city.strip().lower()
    if not clean:
        return "city"
    ascii_str = unicodedata.normalize("NFKD", clean).encode("ascii", "ignore").decode("ascii")
    raw_slug = re.sub(r"[^a-z0-9]+", "-", ascii_str).strip("-")
    digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:8]
    if not raw_slug:
        return f"city-{digest}"
    if len(raw_slug) > 48:
        return f"{raw_slug[:48].rstrip('-')}-{digest}"
    return raw_slug


def compute_geodesic_bbox(
    lat_center: float,
    lng_center: float,
    south: float,
    west: float,
    north: float,
    east: float,
    min_half_km: float = 8.0,
    max_half_km: float = 35.0,
) -> tuple[list[float], float]:
    """Clamp bounding box using cos(lat)-corrected geodesic spans and compute km2 area."""
    cos_lat = max(math.cos(math.radians(lat_center)), 0.2)
    min_dlat = min_half_km / 111.32
    max_dlat = max_half_km / 111.32
    min_dlng = min_half_km / (111.32 * cos_lat)
    max_dlng = max_half_km / (111.32 * cos_lat)

    half_dlat = min(max((north - south) / 2.0, min_dlat), max_dlat)
    half_dlng = min(max((east - west) / 2.0, min_dlng), max_dlng)

    s = round(max(-85.0, lat_center - half_dlat), 5)
    n = round(min(85.0, lat_center + half_dlat), 5)
    w = round(max(-180.0, lng_center - half_dlng), 5)
    e = round(min(180.0, lng_center + half_dlng), 5)

    height_km = (n - s) * 111.32
    width_km = (e - w) * 111.32 * cos_lat
    area_km2 = round(max(1.0, height_km * width_km), 2)
    return [s, w, n, e], area_km2


def _geolocator() -> Nominatim:
    return Nominatim(user_agent=_USER_AGENT)


def _match_curated_city(clean: str) -> Optional[dict]:
    """Match a city query against curated major cities as a resilient fallback."""
    low = clean.lower()
    for item in _CURATED_CITIES:
        name_low = item["name"].lower()
        disp_low = item["display_name"].lower()
        if low == name_low or low == disp_low or low.startswith(f"{name_low},"):
            lat, lng = item["lat"], item["lng"]
            bbox, area_km2 = compute_geodesic_bbox(
                lat, lng, lat - 0.18, lng - 0.18, lat + 0.18, lng + 0.18
            )
            return {
                "city": item["display_name"],
                "display_name": item["display_name"],
                "lat": lat,
                "lng": lng,
                "bbox": bbox,
                "city_area_km2": area_km2,
                "country_code": None,
            }
    return None


def get_city_bbox(city_name: str) -> Optional[dict]:
    """Resolve city name to normalized CityInfo dict, using SQLite cache and curated fallback."""
    clean = city_name.strip()
    if not clean:
        return None

    cache = get_cache()
    settings = get_settings()
    key = make_key("city_bbox", clean.lower())
    cached = cache.get("geocode", key)
    if cached is not None:
        return cached

    geolocator = _geolocator()
    try:
        _wait_rate_limit()
        location = geolocator.geocode(clean, exactly_one=True, timeout=10, addressdetails=True)
    except (GeocoderTimedOut, GeocoderServiceError, Exception) as exc:
        curated = _match_curated_city(clean)
        if curated is not None:
            cache.set("geocode", key, curated, settings.geocode_ttl_s)
            return curated
        raise GeocodingUnavailableError(
            "Geocoding service temporarily unavailable. Please retry shortly."
        ) from exc

    if not location:
        curated = _match_curated_city(clean)
        if curated is not None:
            cache.set("geocode", key, curated, settings.geocode_ttl_s)
            return curated
        return None

    raw = getattr(location, "raw", {}) or {}
    if "boundingbox" in raw and len(raw["boundingbox"]) == 4:
        bb = raw["boundingbox"]
        south, north, west, east = float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])
        lat_c = (south + north) / 2.0
        if west > east:
            # Antimeridian-crossing bbox
            lng_c = float(location.longitude)
            half_span = ((360.0 - west) + east) / 2.0
            west = lng_c - half_span
            east = lng_c + half_span
        else:
            lng_c = (west + east) / 2.0
    else:
        lat_c = float(location.latitude)
        lng_c = float(location.longitude)
        south, north = lat_c - 0.18, lat_c + 0.18
        west, east = lng_c - 0.18, lng_c + 0.18

    bbox, area_km2 = compute_geodesic_bbox(lat_c, lng_c, south, west, north, east)
    addr = raw.get("address", {}) if isinstance(raw, dict) else {}
    country_code = (addr.get("country_code") or "").upper() or None

    result = {
        "city": location.address,
        "display_name": location.address,
        "lat": round(lat_c, 5),
        "lng": round(lng_c, 5),
        "bbox": bbox,
        "city_area_km2": area_km2,
        "country_code": country_code,
    }
    cache.set("geocode", key, result, settings.geocode_ttl_s)
    return result


def search_cities(query: str, limit: int = 6) -> list[dict]:
    """Worldwide city autocomplete backed by Nominatim + SQLite cache + curated fast fallback."""
    clean = query.strip()
    if len(clean) < 2:
        return []

    cache = get_cache()
    settings = get_settings()
    key = make_key("search", clean.lower(), limit)
    cached = cache.get("geocode", key)
    if cached is not None:
        return cached

    results: list[dict] = []
    try:
        _wait_rate_limit()
        locations = _geolocator().geocode(
            clean,
            exactly_one=False,
            limit=limit,
            timeout=6,
            addressdetails=True,
            featuretype="settlement",
        )
        if locations:
            seen = set()
            for loc in locations:
                raw = getattr(loc, "raw", {}) or {}
                addr = raw.get("address", {}) if isinstance(raw, dict) else {}
                short_name = (
                    addr.get("city")
                    or addr.get("town")
                    or addr.get("village")
                    or addr.get("municipality")
                    or addr.get("state")
                    or loc.address.split(",")[0].strip()
                )
                dedup_key = f"{short_name.lower()}:{round(loc.latitude, 1)}:{round(loc.longitude, 1)}"
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                results.append(
                    {
                        "name": short_name,
                        "display_name": loc.address,
                        "lat": round(float(loc.latitude), 4),
                        "lng": round(float(loc.longitude), 4),
                        "country": addr.get("country"),
                        "type": raw.get("addresstype") or raw.get("type"),
                    }
                )
    except (GeocoderTimedOut, GeocoderServiceError, Exception):
        results = []

    if not results:
        q_low = clean.lower()
        results = [
            c for c in _CURATED_CITIES
            if q_low in c["name"].lower() or q_low in c["display_name"].lower()
        ][:limit]

    if results:
        cache.set("geocode", key, results, settings.geocode_ttl_s)
    return results


def reverse_geocode_with_meta(
    lat: Optional[float],
    lng: Optional[float],
    allow_network: bool = True,
) -> tuple[Optional[str], bool]:
    """Convert (lat, lng) into a cached short place name and indicate whether it came from cache."""
    if lat is None or lng is None:
        return None, False

    lat_r = round(float(lat), 3)
    lng_r = round(float(lng), 3)
    cache = get_cache()
    settings = get_settings()
    key = make_key("revgeo", lat_r, lng_r)
    cached = cache.get("revgeo", key)
    if cached is not None:
        return (cached or None), True

    if not allow_network:
        return None, False

    try:
        _wait_rate_limit()
        location = _geolocator().reverse(
            (lat_r, lng_r),
            exactly_one=True,
            timeout=6,
            zoom=14,
            addressdetails=True,
        )
        if not location:
            cache.set("revgeo", key, "", settings.geocode_ttl_s)
            return None, False

        raw = getattr(location, "raw", {}) or {}
        addr = raw.get("address", {}) if isinstance(raw, dict) else {}
        for field in (
            "suburb",
            "neighbourhood",
            "quarter",
            "city_district",
            "village",
            "town",
            "hamlet",
            "city",
            "county",
            "state",
        ):
            if addr.get(field):
                val = str(addr[field])
                cache.set("revgeo", key, val, settings.geocode_ttl_s)
                return val, False

        if location.address:
            val = location.address.split(",")[0].strip()
            cache.set("revgeo", key, val, settings.geocode_ttl_s)
            return val, False
    except (GeocoderTimedOut, GeocoderServiceError, Exception):
        return None, False

    return None, False


def reverse_geocode(lat: Optional[float], lng: Optional[float]) -> Optional[str]:
    """Convert (lat, lng) into a cached short local place name."""
    name, _ = reverse_geocode_with_meta(lat, lng, allow_network=True)
    return name
