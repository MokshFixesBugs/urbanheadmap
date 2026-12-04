"""Gemini-powered cooling suggestions for urban heat hotspots."""
import json
import os
import urllib.request
import urllib.error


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

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL   = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
GEMINI_URL     = (
    f"https://generativelanguage.googleapis.com/v1/models/"
    f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
)

SYSTEM_PROMPT = """You are an urban climatology expert advising city planners and residents
on reducing Urban Heat Island (UHI) effects. Given a city's real satellite-derived heat data,
return practical, area-specific cooling measures. Be concrete and actionable.

Return ONLY a JSON object with this exact structure (no markdown, no commentary):
{
  "summary": "one or two sentence overall assessment of the heat situation",
  "hotspot_advisories": [
    {
      "zone": "zone or area name from the data",
      "temperature": "peak or mean LST in Celsius",
      "risk": "LOW | MODERATE | HIGH | CRITICAL",
      "immediate_actions": ["action 1", "action 2", "action 3"],
      "infrastructure": ["infrastructure measure 1", "infrastructure measure 2"],
      "policy": ["policy or planning recommendation 1", "policy or planning recommendation 2"]
    }
  ],
  "general_recommendations": ["city-wide recommendation 1", "city-wide recommendation 2", "..."]
}

Rules:
- Populate hotspot_advisories for each hotspot zone provided, prioritizing the hottest.
- immediate_actions are short-term, no-cost or low-cost steps residents and local admins can take today.
- infrastructure are medium/long-term built-environment interventions (green roofs, cool pavements, water bodies, tree canopy, etc.).
- policy are governance / zoning / planning recommendations.
- Base severity on the LST: <32C LOW, 32-38 MODERATE, 38-45 HIGH, >45 CRITICAL.
- Keep each action concise (under 12 words)."""


def _build_user_prompt(city_name, data):
    """Construct a compact data summary for Gemini."""
    hotspots = data.get("hotspots", [])[:8]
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
    lines.append("Hotspots (lat, lng, zone, LST):")
    for h in hotspots:
        lines.append(
            f"  [{h.get('zone','?')}] lat={h.get('lat'):.4f}, "
            f"lng={h.get('lng'):.4f}, LST={h.get('lst')}C"
        )
    return "\n".join(str(l) for l in lines)


def get_gemini_suggestions(city_name: str, data: dict) -> dict:
    """Call Gemini and return parsed JSON cooling suggestions."""
    if not GEMINI_API_KEY:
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

    req = urllib.request.Request(
        GEMINI_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API error {e.code}: {body[:500]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Gemini request failed: {e.reason}")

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
