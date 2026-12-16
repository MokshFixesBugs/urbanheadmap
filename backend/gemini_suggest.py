"""Gemini-powered cooling suggestions for urban heat hotspots."""
import json
import os
import time
import urllib.request
import urllib.error

from geocoder import reverse_geocode


def _load_env():
    """Load key=value pairs from backend/.env into os.environ (without overriding)."""
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_env()

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1/models"

SYSTEM_PROMPT = """You are an urban climatology expert advising city planners and residents
on reducing Urban Heat Island (UHI) effects. Given a city's real satellite-derived heat data,
return practical, area-specific cooling measures. Be concrete and actionable.

Return ONLY a JSON object with this exact structure (no markdown, no commentary):
{
  "summary": "one or two sentence overall assessment of the heat situation",
  "hotspot_advisories": [
    {
      "location": "the exact place name provided for this hotspot",
      "latitude": 19.0760,
      "longitude": 72.8777,
      "zone": "zone or area name from the data",
      "temperature": "peak or mean LST in Celsius",
      "risk": "LOW | MODERATE | HIGH | CRITICAL",
      "reason": "1-2 sentences explaining WHY this specific area is a heat hotspot (built-up density, impervious surfaces, sparse vegetation, industrial activity, urban geometry, etc.)",
      "immediate_actions": ["action 1", "action 2", "action 3"],
      "infrastructure": ["infrastructure measure 1", "infrastructure measure 2"],
      "policy": ["policy or planning recommendation 1", "policy or planning recommendation 2"]
    }
  ],
  "general_recommendations": ["city-wide recommendation 1", "city-wide recommendation 2", "..."]
}

Rules:
- Populate hotspot_advisories for each hotspot provided, prioritizing the hottest.
- For every hotspot, copy the exact "name", "lat" and "lng" values given in the data into
  "location", "latitude" and "longitude". Never invent or guess coordinates or place names.
- reason must explain the underlying urban-heat drivers for that specific area, not a generic statement.
- immediate_actions are short-term, no-cost or low-cost steps residents and local admins can take today.
- infrastructure are medium/long-term built-environment interventions (green roofs, cool pavements, water bodies, tree canopy, etc.).
- policy are governance / zoning / planning recommendations.
- Base severity on the LST: <32C LOW, 32-38 MODERATE, 38-45 HIGH, >45 CRITICAL.
- Keep each action concise (under 12 words)."""


def _enrich_hotspots(hotspots):
    """Attach a human-readable place name to each hotspot via reverse geocoding."""
    enriched = []
    for idx, h in enumerate(hotspots):
        name = None
        try:
            name = reverse_geocode(h.get("lat"), h.get("lng"))
        except Exception:
            name = None
        if not name:
            name = f"{h.get('zone', 'Unknown')} area"
        enriched.append({**h, "name": name})
        # Pace requests to respect the Nominatim usage policy (max ~1 req/s)
        if idx < len(hotspots) - 1:
            time.sleep(1.1)
    return enriched


def _build_user_prompt(city_name, data):
    """Construct a compact data summary for Gemini."""
    hotspots = _enrich_hotspots(data.get("hotspots", [])[:8])
    zone_stats = data.get("zone_stats", {})
    lines = [
        f"City: {city_name}",
        f"UHI intensity: {data.get('uhi_intensity')} C",
        f"Urban mean LST: {data.get('urban_lst')} C",
        f"Rural mean LST: {data.get('rural_lst')} C",
        f"Peak LST: {data.get('peak_lst')} C",
        f"Average NDVI: {data.get('avg_ndvi')}",
        "",
        "Zone mean LST and NDVI:",
    ]
    for z, v in zone_stats.items():
        lines.append(f"  {z}: LST={v.get('lst')}C, NDVI={v.get('ndvi')}")
    lines.append("")
    lines.append("Hotspots (name, lat, lng, zone, LST) — use these exact values:")
    for h in hotspots:
        lines.append(
            f"  name=\"{h.get('name')}\", lat={h.get('lat'):.4f}, "
            f"lng={h.get('lng'):.4f}, zone={h.get('zone','?')}, LST={h.get('lst')}C"
        )
    return "\n".join(str(l) for l in lines)


def get_gemini_suggestions(city_name: str, data: dict) -> dict:
    """Call Gemini and return parsed JSON cooling suggestions."""
    _load_env()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash").strip() or "gemini-3.5-flash"
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to backend/.env or set the "
            "GEMINI_API_KEY environment variable."
        )

    prompt = SYSTEM_PROMPT + "\n\n--- CITY DATA ---\n" + _build_user_prompt(city_name, data)

    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 8192,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")

    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace").replace(api_key, "[REDACTED]")
        raise RuntimeError(f"Gemini API error {e.code}: {body[:500]}")
    except urllib.error.URLError as e:
        reason = str(e.reason).replace(api_key, "[REDACTED]")
        raise RuntimeError(f"Gemini request failed: {reason}")

    try:
        text = result["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"Unexpected Gemini response: {json.dumps(result)[:300]}")

    text = text.strip()
    # Strip markdown code fences if present despite responseMimeType
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # Fallback: try to extract first {...} block
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            parsed = json.loads(text[start:end + 1])
        else:
            raise RuntimeError("Gemini returned non-JSON content")

    return parsed
