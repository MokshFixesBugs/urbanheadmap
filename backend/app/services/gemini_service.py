"""AI cooling advisory service using official google-genai SDK + deterministic fallback."""
from __future__ import annotations

import logging
import math
import re
import threading
from typing import Any, Optional

from google import genai
from google.genai import types

from app.cache import get_cache, make_key
from app.config import get_settings
from app.request_keys import (
    get_effective_gemini_keys,
    get_effective_gemini_models,
    has_request_gemini_overrides,
)
from app.schemas import SuggestionsPayload
from app.services.security import redact_secrets

logger = logging.getLogger("uhi.gemini")

_SYSTEM_INSTRUCTIONS = """You are a senior urban climatologist advising municipal planners and residents
on reducing Urban Heat Island (UHI) intensity. Given real satellite-derived heat metrics, diurnal
day/night SUHI, surface albedo, vegetation NDVI, ambient weather, and population exposure:
- Populate hotspot_advisories for each hotspot provided (using the EXACT location, latitude, longitude, and zone values provided).
- Classify risk from LST: <32C LOW, 32-38C MODERATE, 38-45C HIGH, >45C CRITICAL.
- Explain specific physical drivers (canyon geometry, low albedo, sparse canopy, waste heat, population density).
- Provide concrete, concise immediate actions (<12 words), medium/long-term infrastructure upgrades, and zoning/policy measures.
- Keep recommendations scientifically grounded and directly tied to the supplied metrics.
- Write in plain, direct technical prose; avoid generic clichés, promotional hype, emojis, or filler transitions."""

_CONTROL_CHARS_RE = re.compile(r"[\r\n\t\x00-\x1f\x7f]+")
_AUTH_ERROR_MARKERS = (
    "api_key_invalid",
    "api key not valid",
    "invalid api key",
    "unauthenticated",
    "permission_denied",
    "permission denied",
    "401",
    "403",
)

_gemini_state_lock = threading.Lock()
_last_key_slot: Optional[str] = None
_last_model: Optional[str] = None
_last_error: Optional[str] = None


def _redact_secret(message: Any, api_key: str = "") -> str:
    """Scrub API keys from exception text before logging."""
    return redact_secrets(message, api_key)


def _is_auth_key_error(exc: Exception) -> bool:
    """Detect invalid/revoked/unauthorized API key errors that warrant immediate key failover."""
    msg = str(exc).lower()
    return any(marker in msg for marker in _AUTH_ERROR_MARKERS)


def reset_gemini_runtime_status() -> None:
    """Clear runtime Gemini key-slot tracking (on key updates or tests)."""
    global _last_key_slot, _last_model, _last_error
    with _gemini_state_lock:
        _last_key_slot = None
        _last_model = None
        _last_error = None


def get_gemini_runtime_status() -> dict[str, Optional[str]]:
    """Return last active Gemini key slot and sanitized error status."""
    with _gemini_state_lock:
        return {
            "active_slot": _last_key_slot,
            "last_model": _last_model,
            "last_error": _last_error,
        }


def verify_gemini_key(api_key: str, model_name: str) -> tuple[bool, str]:
    """Validate a Gemini API key via lightweight model metadata lookup (zero token cost)."""
    clean_key = (api_key or "").strip()
    clean_model = (model_name or "").strip() or "gemini-3.5-flash"
    if not clean_key:
        return False, "API key is not configured."

    try:
        client = genai.Client(api_key=clean_key, http_options=types.HttpOptions(timeout=12_000))
        client.models.get(model=clean_model)
        return True, f"Verified ({clean_model} reachable)"
    except Exception as exc:
        if _is_auth_key_error(exc):
            return False, "Authentication failed: API key was rejected by Gemini."
        safe_msg = redact_secrets(exc, clean_key)
        if len(safe_msg) > 140:
            safe_msg = safe_msg[:137] + "..."
        return False, f"Verification failed: {safe_msg}"


def _clean_text(val: Any, max_len: int, default: str = "") -> str:
    if val is None or isinstance(val, (dict, list)):
        return default
    cleaned = _CONTROL_CHARS_RE.sub(" ", str(val)).strip()
    if not cleaned:
        return default
    if len(cleaned) <= max_len:
        return cleaned
    clipped = cleaned[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return clipped or cleaned[:max_len]


def _safe_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return num


def _sanitize_advisory_data(data: Optional[dict]) -> dict:
    """Coerce untrusted or partial telemetry into bounded, finite, injection-safe structures."""
    raw = data if isinstance(data, dict) else {}
    diurnal = raw.get("diurnal") if isinstance(raw.get("diurnal"), dict) else {}
    weather = raw.get("weather") if isinstance(raw.get("weather"), dict) else {}
    pop = raw.get("population_exposure") if isinstance(raw.get("population_exposure"), dict) else {}

    raw_zones = raw.get("zone_stats") if isinstance(raw.get("zone_stats"), dict) else {}
    zone_stats: dict[str, dict[str, Optional[float]]] = {}
    for idx, (z_key, z_val) in enumerate(raw_zones.items()):
        if idx >= 8:
            break
        if not isinstance(z_val, dict):
            continue
        z_name = _clean_text(z_key, 48)
        if not z_name:
            continue
        zone_stats[z_name] = {
            "lst": _safe_float(z_val.get("lst")),
            "ndvi": _safe_float(z_val.get("ndvi")),
            "albedo": _safe_float(z_val.get("albedo")),
        }

    raw_hotspots = raw.get("hotspots") if isinstance(raw.get("hotspots"), list) else []
    hotspots: list[dict[str, Any]] = []
    default_lat = _safe_float(raw.get("lat"), 0.0) or 0.0
    default_lng = _safe_float(raw.get("lng"), 0.0) or 0.0
    for item in raw_hotspots:
        if len(hotspots) >= 6:
            break
        if not isinstance(item, dict):
            continue
        zone = _clean_text(item.get("zone"), 48, "Mixed")
        location = _clean_text(item.get("location"), 120, zone)
        hotspots.append(
            {
                "location": location,
                "lat": _safe_float(item.get("lat"), default_lat),
                "lng": _safe_float(item.get("lng"), default_lng),
                "zone": zone,
                "lst": _safe_float(item.get("lst")),
                "ndvi": _safe_float(item.get("ndvi")),
                "albedo": _safe_float(item.get("albedo")),
                "pop_density": _safe_float(item.get("pop_density")),
                "reason": _clean_text(item.get("reason"), 420, ""),
            }
        )

    return {
        "lat": default_lat,
        "lng": default_lng,
        "uhi_intensity": _safe_float(raw.get("uhi_intensity")),
        "urban_lst": _safe_float(raw.get("urban_lst")),
        "rural_lst": _safe_float(raw.get("rural_lst")),
        "peak_lst": _safe_float(raw.get("peak_lst")),
        "p90_lst": _safe_float(raw.get("p90_lst")),
        "avg_ndvi": _safe_float(raw.get("avg_ndvi")),
        "avg_albedo": _safe_float(raw.get("avg_albedo")),
        "diurnal": {
            "night_uhi_intensity": _safe_float(diurnal.get("night_uhi_intensity")),
        },
        "weather": {
            "air_temp_c": _safe_float(weather.get("air_temp_c")),
            "heat_index_c": _safe_float(weather.get("heat_index_c")),
            "relative_humidity_pct": _safe_float(weather.get("relative_humidity_pct")),
        },
        "population_exposure": {
            "exposed_extreme_pop": _safe_float(pop.get("exposed_extreme_pop")),
            "exposed_pct": _safe_float(pop.get("exposed_pct")),
        },
        "zone_stats": zone_stats,
        "hotspots": hotspots,
    }


def _build_prompt(city_name: str, data: dict) -> str:
    diurnal = data.get("diurnal") or {}
    weather = data.get("weather") or {}
    pop = data.get("population_exposure") or {}
    hotspots = data.get("hotspots") or []
    zone_stats = data.get("zone_stats") or {}

    lines = [
        f"City: {_clean_text(city_name, 160)}",
        f"Daytime SUHI Intensity: {data.get('uhi_intensity')} C (Urban={data.get('urban_lst')} C, Rural={data.get('rural_lst')} C)",
        f"Nighttime SUHI Intensity: {diurnal.get('night_uhi_intensity')} C",
        f"Peak LST: {data.get('peak_lst')} C | P90 LST: {data.get('p90_lst')} C",
        f"Avg NDVI: {data.get('avg_ndvi')} | Avg Albedo: {data.get('avg_albedo')}",
        f"Ambient Air Temp: {weather.get('air_temp_c')} C | Heat Index: {weather.get('heat_index_c')} C | RH: {weather.get('relative_humidity_pct')}%",
        f"Population Exposed to Extreme Heat (>P90 LST): {pop.get('exposed_extreme_pop')} ({pop.get('exposed_pct')}%)",
        "",
        "Zone Summary:",
    ]
    for z, v in zone_stats.items():
        lines.append(f"  {z}: LST={v.get('lst')}C, NDVI={v.get('ndvi')}, Albedo={v.get('albedo')}")
    lines.append("")
    lines.append("Priority Hotspots (copy exact location, latitude, longitude, zone):")
    for h in hotspots:
        lat_v = float(h["lat"]) if h.get("lat") is not None else 0.0
        lng_v = float(h["lng"]) if h.get("lng") is not None else 0.0
        lines.append(
            f'  location="{h["location"]}", '
            f'lat={lat_v:.4f}, lng={lng_v:.4f}, '
            f'zone="{h["zone"]}", LST={h.get("lst")}C, '
            f'NDVI={h.get("ndvi")}, Albedo={h.get("albedo")}, PopDensity={h.get("pop_density")}/km2'
        )
    return "\n".join(lines)


def _risk_for_lst(lst: float) -> str:
    if lst > 45.0:
        return "CRITICAL"
    if lst >= 38.0:
        return "HIGH"
    if lst >= 32.0:
        return "MODERATE"
    return "LOW"


def build_rule_based_advisory(city_name: str, data: dict) -> dict:
    """Deterministic climate-science fallback advisory when Gemini is unconfigured or unavailable."""
    safe = _sanitize_advisory_data(data)
    uhi = safe["uhi_intensity"] if safe["uhi_intensity"] is not None else 0.0
    peak = safe["peak_lst"] if safe["peak_lst"] is not None else 38.0
    ndvi = safe["avg_ndvi"] if safe["avg_ndvi"] is not None else 0.2
    albedo = safe["avg_albedo"] if safe["avg_albedo"] is not None else 0.16
    clean_city = _clean_text(city_name, 160, "Target City")

    if uhi < 0:
        summary = (
            f"{clean_city} exhibits a net daytime Urban Cool Island ({uhi:+.2f}°C) relative to arid surroundings, "
            f"though localized impervious cores reach {peak:.1f}°C and warrant targeted shade and cool-roof upgrades."
        )
    elif uhi > 5.0:
        summary = (
            f"{clean_city} faces severe urban heat stress (+{uhi:.2f}°C SUHI, peak {peak:.1f}°C) driven by "
            f"low vegetation cover (NDVI {ndvi:.2f}) and heat-retaining surfaces (albedo {albedo:.2f})."
        )
    else:
        summary = (
            f"{clean_city} shows moderate surface warming ({uhi:+.2f}°C SUHI, peak {peak:.1f}°C); expanding "
            f"street tree canopy and high-SRI roofs in top hotspots can yield rapid localized relief."
        )

    zone_playbooks: dict[str, tuple[list[str], list[str], list[str]]] = {
        "Industrial": (
            [
                "Shift heavy yard work and loading schedules outside 11:00–16:00 peak.",
                "Install misted rest shelters and drinking stations near shift gates.",
                "Audit rooftop exhaust plumes and outdoor storage heat exposure.",
            ],
            [
                "Coat metal and concrete warehouse roofs with SRI >= 82 reflective membranes.",
                "Replace dark asphalt staging yards with high-albedo concrete or gravel.",
            ],
            [
                "Require reflective roof standards on industrial renewal and expansion permits.",
                "Offer utility rebates for rooftop solar canopies shading active sheds.",
            ],
        ),
        "CBD": (
            [
                "Deploy temporary shade canopies at major transit interchanges and crossings.",
                "Extend air-conditioned public lobby and cooling-center hours during advisories.",
                "Redirect peak delivery idling away from narrow street canyons.",
            ],
            [
                "Retrofit flat commercial podiums with cool roofs or irrigated green decks.",
                "Plant narrow-crown shade trees in structural soil trenches along sidewalks.",
            ],
            [
                "Enforce step-back massing and sky-view rules along ventilation corridors.",
                "Mandate minimum SRI >= 82 on commercial reroofing permits.",
            ],
        ),
        "Residential": (
            [
                "Open neighborhood cooling rooms and shaded hydration points from 11:00–16:00.",
                "Issue targeted heat alerts to elderly residents and informal rooftop housing.",
                "Shade schoolyards, bus stops, and local market lanes with UV fabric sails.",
            ],
            [
                "Subsidize white elastomeric roof coatings for dense low-rise masonry blocks.",
                "Plant drought-tolerant native shade trees along residential footpaths.",
            ],
            [
                "Tie municipal tree-planting budgets to neighborhoods scoring >70 on Heat-Equity Risk.",
                "Adopt passive cross-ventilation and shading standards in housing codes.",
            ],
        ),
        "Parks": (
            [
                "Schedule early-morning soil irrigation to sustain midday evaporative cooling.",
                "Add shaded seating and drinking water kiosks along exposed park edges.",
                "Protect existing mature trees from heat stress and root compaction.",
            ],
            [
                "Restore bare soil patches with multi-layered native canopy and groundcover.",
                "Buffer heat advection from adjacent arterials using dense perimeter tree belts.",
            ],
            [
                "Enforce no-net-loss canopy rules and protect permeable open space from paving.",
                "Link neighborhood parks into continuous shaded greenways.",
            ],
        ),
        "Suburban": (
            [
                "Shade exposed transit stops, parking corridors, and pedestrian connectors.",
                "Coordinate outdoor construction hours to avoid afternoon radiant peaks.",
                "Expand neighborhood heat-health outreach during dry pre-monsoon spells.",
            ],
            [
                "Convert bare lots and wide asphalt shoulders into bioswales and tree strips.",
                "Use high-albedo sealants on commercial parking lots and feeder roads.",
            ],
            [
                "Require minimum tree-canopy ratios in new suburban subdivision approvals.",
                "Incentivize cool-roof adoption for single-family and low-rise builders.",
            ],
        ),
    }

    advisories = []
    for h in safe["hotspots"][:5]:
        lst_val = h["lst"] if h.get("lst") is not None else peak
        zone = h["zone"] or "Mixed"
        loc = h["location"] or f"{zone} Sector"
        lat_val = h["lat"] if h.get("lat") is not None else safe["lat"]
        lng_val = h["lng"] if h.get("lng") is not None else safe["lng"]
        reason = h["reason"] or f"Dense {zone} impervious fabric with low albedo absorbs peak solar radiation."
        imm, infra, pol = zone_playbooks.get(zone, zone_playbooks["Residential"])
        advisories.append(
            {
                "location": loc,
                "latitude": round(float(lat_val), 5),
                "longitude": round(float(lng_val), 5),
                "zone": zone,
                "temperature": f"{lst_val:.1f}°C",
                "risk": _risk_for_lst(lst_val),
                "reason": reason,
                "immediate_actions": list(imm),
                "infrastructure": list(infra),
                "policy": list(pol),
            }
        )

    general = [
        "Prioritize street tree planting in neighborhoods scoring >70 on the Heat-Equity Priority index.",
        "Adopt cool-pavement sealants on high-traffic asphalt corridors and transit plazas.",
        "Preserve nocturnal ventilation corridors via urban canyon step-back zoning rules.",
        "Integrate real-time heat-health alerts with cooling center transit access.",
    ]

    validated = SuggestionsPayload(
        summary=summary,
        hotspot_advisories=advisories,
        general_recommendations=general,
    )
    return validated.model_dump()


def get_cooling_advisory(
    city_name: str,
    data: Optional[dict] = None,
    *,
    trusted_server_data: bool = False,
    force_refresh: bool = False,
) -> dict:
    """Generate structured cooling advisory via google-genai SDK with primary->fallback key & rule fallback."""
    global _last_key_slot, _last_model, _last_error
    settings = get_settings()
    cache = get_cache()
    clean_city = _clean_text(city_name, 160, "Target City")
    sanitized = _sanitize_advisory_data(data)

    key_candidates = get_effective_gemini_keys()
    primary_model, fallback_model = get_effective_gemini_models()
    is_request_override = has_request_gemini_overrides()
    secret_values = [k for _, k in key_candidates]
    mode_tag = "gemini_ai" if key_candidates else "rule_based_fallback"
    namespace = "advisory" if trusted_server_data else "advisory_custom"
    key = make_key(
        "advisory_v3",
        clean_city.lower(),
        mode_tag,
        primary_model,
        fallback_model,
        sanitized,
    )

    if not force_refresh:
        cached = cache.get(namespace, key)
        if cached is not None:
            return cached

    if not key_candidates:
        result = {
            "city": clean_city,
            "source": "rule_based_fallback",
            "model": None,
            "key_slot": None,
            "suggestions": build_rule_based_advisory(clean_city, sanitized),
        }
        cache.set(namespace, key, result, settings.advisory_ttl_s)
        return result

    prompt = f"--- CITY TELEMETRY ---\n{_build_prompt(clean_city, sanitized)}"
    models_to_try = [primary_model]
    if fallback_model and fallback_model not in models_to_try:
        models_to_try.append(fallback_model)

    last_err: Optional[Exception] = None

    for key_slot, api_key in key_candidates:
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=35_000))
        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=_SYSTEM_INSTRUCTIONS,
                        temperature=0.25,
                        max_output_tokens=4096,
                        response_mime_type="application/json",
                        response_schema=SuggestionsPayload,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    ),
                )
                if response.parsed is not None:
                    parsed_dict = (
                        response.parsed.model_dump()
                        if isinstance(response.parsed, SuggestionsPayload)
                        else SuggestionsPayload.model_validate(response.parsed).model_dump()
                    )
                elif response.text:
                    parsed_dict = SuggestionsPayload.model_validate_json(response.text).model_dump()
                else:
                    raise RuntimeError("Empty Gemini response")

                if not is_request_override:
                    with _gemini_state_lock:
                        _last_key_slot = key_slot
                        _last_model = model_name
                        _last_error = None

                result = {
                    "city": clean_city,
                    "source": "gemini_ai",
                    "model": model_name,
                    "key_slot": key_slot,
                    "suggestions": parsed_dict,
                }
                cache.set(namespace, key, result, settings.advisory_ttl_s)
                return result
            except Exception as exc:
                last_err = exc
                redacted = redact_secrets(exc, *secret_values)
                logger.warning(
                    "Gemini key_slot=%s model=%s failed (%s); trying next fallback",
                    key_slot,
                    model_name,
                    redacted,
                )
                if _is_auth_key_error(exc):
                    break

    # Do NOT cache transient runtime Gemini errors so subsequent calls recover cleanly.
    redacted_last = redact_secrets(last_err, *secret_values)
    if not is_request_override:
        with _gemini_state_lock:
            _last_error = redacted_last
    logger.warning(
        "All Gemini keys/models failed (%s); returning deterministic rule-based advisory",
        redacted_last,
    )
    return {
        "city": clean_city,
        "source": "rule_based_fallback",
        "model": None,
        "key_slot": None,
        "suggestions": build_rule_based_advisory(clean_city, sanitized),
    }
