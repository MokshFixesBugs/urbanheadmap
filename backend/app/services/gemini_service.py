"""AI cooling advisory service using official google-genai SDK + deterministic fallback."""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

from google import genai
from google.genai import types

from app.cache import get_cache, make_key
from app.config import get_settings
from app.schemas import SuggestionsPayload

logger = logging.getLogger("uhi.gemini")
_KEY_PARAM_RE = re.compile(r"([?&](?:api_?key|key)=)[^&\s'\"]+", re.IGNORECASE)


def _redact_secret(message: Any, api_key: str = "") -> str:
    """Scrub API keys from exception text before logging."""
    text = str(message)
    if api_key:
        text = text.replace(api_key, "[REDACTED]")
    return _KEY_PARAM_RE.sub(r"\1[REDACTED]", text)

_SYSTEM_INSTRUCTIONS = """You are a senior urban climatologist advising municipal planners and residents
on reducing Urban Heat Island (UHI) intensity. Given real satellite-derived heat metrics, diurnal
day/night SUHI, surface albedo, vegetation NDVI, ambient weather, and population exposure:
- Populate hotspot_advisories for each hotspot provided (using the EXACT location, latitude, longitude, and zone values provided).
- Classify risk from LST: <32C LOW, 32-38C MODERATE, 38-45C HIGH, >45C CRITICAL.
- Explain specific physical drivers (canyon geometry, low albedo, sparse canopy, waste heat, population density).
- Provide concrete, concise immediate actions (<12 words), medium/long-term infrastructure upgrades, and zoning/policy measures.
- Keep recommendations scientifically grounded and directly tied to the supplied metrics."""


def _build_prompt(city_name: str, data: dict) -> str:
    diurnal = data.get("diurnal") or {}
    weather = data.get("weather") or {}
    pop = data.get("population_exposure") or {}
    hotspots = (data.get("hotspots") or [])[:6]
    zone_stats = data.get("zone_stats") or {}

    lines = [
        f"City: {city_name}",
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
        lines.append(
            f'  location="{h.get("location") or h.get("zone")}", '
            f'lat={float(h.get("lat", 0)):.4f}, lng={float(h.get("lng", 0)):.4f}, '
            f'zone="{h.get("zone", "Mixed")}", LST={h.get("lst")}C, '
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
    uhi = float(data.get("uhi_intensity") or 0.0)
    peak = float(data.get("peak_lst") or 38.0)
    ndvi = float(data.get("avg_ndvi") or 0.2)
    albedo = float(data.get("avg_albedo") or 0.16)

    if uhi < 0:
        summary = (
            f"{city_name} exhibits a net daytime Urban Cool Island ({uhi:+.2f}°C) relative to arid surroundings, "
            f"though localized impervious cores reach {peak:.1f}°C and warrant targeted shade and cool-roof upgrades."
        )
    elif uhi > 5.0:
        summary = (
            f"{city_name} faces severe urban heat stress (+{uhi:.2f}°C SUHI, peak {peak:.1f}°C) driven by "
            f"low vegetation cover (NDVI {ndvi:.2f}) and heat-retaining surfaces (albedo {albedo:.2f})."
        )
    else:
        summary = (
            f"{city_name} shows moderate surface warming ({uhi:+.2f}°C SUHI, peak {peak:.1f}°C); expanding "
            f"street tree canopy and high-SRI roofs in top hotspots can yield rapid localized relief."
        )

    advisories = []
    for h in (data.get("hotspots") or [])[:5]:
        lst_val = float(h.get("lst") or peak)
        zone = str(h.get("zone") or "Mixed")
        loc = str(h.get("location") or f"{zone} Sector")
        advisories.append(
            {
                "location": loc,
                "latitude": round(float(h.get("lat", data.get("lat", 0.0))), 5),
                "longitude": round(float(h.get("lng", data.get("lng", 0.0))), 5),
                "zone": zone,
                "temperature": f"{lst_val:.1f}°C",
                "risk": _risk_for_lst(lst_val),
                "reason": str(h.get("reason") or f"Dense {zone} impervious fabric with low albedo absorbs peak solar radiation."),
                "immediate_actions": [
                    "Activate shaded hydration and cooling stations during 11:00–16:00 peak.",
                    "Shift outdoor municipal labor and heavy transit schedules earlier.",
                    "Deploy temporary shade sails across exposed pedestrian crossings.",
                ],
                "infrastructure": [
                    "Apply high-SRI elastomeric cool-roof coatings on flat slabs.",
                    "Plant drought-tolerant native shade trees in sidewalk pits.",
                ],
                "policy": [
                    "Mandate minimum SRI ≥ 82 for new commercial and industrial roofs.",
                    "Establish heat-equity canopy targets tied to neighborhood risk scores.",
                ],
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


def get_cooling_advisory(city_name: str, data: dict) -> dict:
    """Generate structured cooling advisory via google-genai SDK with safe fallback."""
    settings = get_settings()
    cache = get_cache()
    hotspot_sig = [
        (round(float(h.get("lat", 0)), 3), round(float(h.get("lng", 0)), 3), h.get("lst"))
        for h in (data.get("hotspots") or [])[:5]
    ]
    key = make_key("advisory", city_name.strip().lower(), data.get("uhi_intensity"), hotspot_sig)
    cached = cache.get("advisory", key)
    if cached is not None:
        return cached

    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        result = {
            "city": city_name,
            "source": "rule_based_fallback",
            "model": None,
            "suggestions": build_rule_based_advisory(city_name, data),
        }
        cache.set("advisory", key, result, settings.advisory_ttl_s)
        return result

    prompt = f"{_SYSTEM_INSTRUCTIONS}\n\n--- CITY TELEMETRY ---\n{_build_prompt(city_name, data)}"
    models_to_try = [settings.gemini_model]
    if "gemini-2.5-flash" not in models_to_try:
        models_to_try.append("gemini-2.5-flash")

    client = genai.Client(api_key=api_key)
    last_err: Optional[Exception] = None

    for model_name in models_to_try:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.25,
                    max_output_tokens=4096,
                    response_mime_type="application/json",
                    response_schema=SuggestionsPayload,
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

            result = {
                "city": city_name,
                "source": "gemini_ai",
                "model": model_name,
                "suggestions": parsed_dict,
            }
            cache.set("advisory", key, result, settings.advisory_ttl_s)
            return result
        except Exception as exc:
            last_err = exc
            logger.warning(
                "Gemini model %s failed (%s); trying next/fallback",
                model_name,
                _redact_secret(exc, api_key),
            )

    logger.warning(
        "All Gemini models failed (%s); returning deterministic rule-based advisory",
        _redact_secret(last_err, api_key),
    )
    result = {
        "city": city_name,
        "source": "rule_based_fallback",
        "model": None,
        "suggestions": build_rule_based_advisory(city_name, data),
    }
    return result
