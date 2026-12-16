"""Tests for Gemini AI advisory structured schema, fallback chain, and rule-based fallback."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.gemini_service import _sanitize_advisory_data, build_rule_based_advisory


def test_gemini_falls_back_gracefully_without_key(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from app.config import get_settings
    get_settings.cache_clear()

    payload = {
        "city": "Mumbai",
        "data": {
            "lat": 19.076,
            "lng": 72.8777,
            "uhi_intensity": 4.2,
            "urban_lst": 39.5,
            "rural_lst": 35.3,
            "peak_lst": 45.8,
            "avg_ndvi": 0.16,
            "avg_albedo": 0.15,
            "hotspots": [
                {
                    "location": "Dharavi",
                    "lat": 19.04,
                    "lng": 72.85,
                    "zone": "Residential",
                    "lst": 45.8,
                    "reason": "High density concrete roofs.",
                }
            ],
            "zone_stats": {"CBD": {"lst": 42.1, "ndvi": 0.08, "albedo": 0.13}},
        },
    }
    res = client.post("/api/suggest", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "rule_based_fallback"
    assert body["suggestions"]["hotspot_advisories"][0]["location"] == "Dharavi"
    assert body["suggestions"]["hotspot_advisories"][0]["risk"] == "CRITICAL"


def test_rule_based_advisory_handles_oasis_effect():
    adv = build_rule_based_advisory(
        "Phoenix",
        {"uhi_intensity": -0.7, "peak_lst": 41.2, "avg_ndvi": 0.18, "avg_albedo": 0.24, "hotspots": []},
    )
    assert "Urban Cool Island" in adv["summary"]
    assert len(adv["general_recommendations"]) >= 3


def test_suggest_without_data_uses_server_telemetry_and_rejects_blank_city(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from app.config import get_settings
    get_settings.cache_clear()

    assert client.post("/api/suggest", json={"city": "   "}).status_code == 422

    mock_city = {
        "city": "Mumbai, India",
        "display_name": "Mumbai, India",
        "lat": 19.0760,
        "lng": 72.8777,
        "bbox": [18.88, 72.77, 19.27, 72.99],
        "city_area_km2": 996.4,
        "country_code": "IN",
    }
    with (
        patch("app.routers.analysis.get_city_bbox", return_value=mock_city),
        patch("app.routers.analysis.fetch_weather", new=AsyncMock(return_value={"available": False})),
        patch("app.services.satellite.fallback_provider.reverse_geocode", return_value="Core"),
        patch("app.services.satellite.fallback_provider.reverse_geocode_with_meta", return_value=("Core", False)),
    ):
        res = client.post("/api/suggest", json={"city": "Mumbai"})
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "rule_based_fallback"
    assert len(body["suggestions"]["general_recommendations"]) >= 3


def test_sanitize_advisory_data_clamps_malformed_fields():
    clean = _sanitize_advisory_data(
        {
            "lat": float("nan"),
            "lng": "not-a-float",
            "uhi_intensity": 4.2,
            "hotspots": [
                {
                    "location": "Core\n\tSector",
                    "lat": 19.04,
                    "lng": 72.85,
                    "zone": "CBD",
                    "lst": float("inf"),
                }
            ],
            "zone_stats": {"CBD": {"lst": 42.1, "ndvi": 0.1, "albedo": 0.14}},
        }
    )
    assert clean["lat"] == 0.0
    assert clean["lng"] == 0.0
    assert clean["uhi_intensity"] == 4.2
    assert clean["hotspots"][0]["location"] == "Core Sector"
    assert clean["hotspots"][0]["lst"] is None


def test_gemini_falls_back_to_flash_lite_on_primary_error(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-primary-test")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
    from app.config import get_settings
    get_settings.cache_clear()

    valid_json = (
        '{"summary":"Cooling plan",'
        '"hotspot_advisories":[{"location":"BKC","latitude":19.06,"longitude":72.86,'
        '"zone":"CBD","temperature":"43.2°C","risk":"HIGH",'
        '"reason":"Low albedo asphalt","immediate_actions":["Open cooling centers"],'
        '"infrastructure":["Cool roofs"],"policy":["Shade mandate"]}],'
        '"general_recommendations":["Increase tree canopy"]}'
    )

    def _generate_content(*, model, contents, config):
        if model == "gemini-primary-test":
            raise RuntimeError("primary quota exhausted")
        return SimpleNamespace(parsed=None, text=valid_json)

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _generate_content

    with patch("google.genai.Client", return_value=mock_client):
        res = client.post(
            "/api/suggest",
            json={"city": "Mumbai", "force_refresh": True, "data": {"uhi_intensity": 3.5, "hotspots": []}},
        )
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "gemini_ai"
    assert body["model"] == "gemini-3.5-flash-lite"
    assert body["suggestions"]["summary"] == "Cooling plan"


def test_secret_redaction_and_env_hygiene(client, monkeypatch, caplog):
    from pathlib import Path
    from app.config import get_settings

    fake_key = "test-fake-gemini-secret-key-000000"
    fake_proj = "secret-gcp-project-999999"
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    monkeypatch.setenv("GEE_PROJECT", fake_proj)
    monkeypatch.setenv("DATA_MODE", "fallback")
    get_settings.cache_clear()

    # 1. /api/health must never leak raw key or project values
    health = client.get("/api/health")
    assert health.status_code == 200
    assert fake_key not in health.text
    assert fake_proj not in health.text
    assert health.json()["gemini_configured"] is True

    # 2. Gemini SDK exception logging must redact API keys
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError(
        f"upstream error at https://generativelanguage.googleapis.com/v1/models?key={fake_key}"
    )
    caplog.clear()
    with caplog.at_level("WARNING", logger="uhi.gemini"):
        with patch("google.genai.Client", return_value=mock_client):
            res = client.post(
                "/api/suggest",
                json={"city": "Delhi", "force_refresh": True, "data": {"uhi_intensity": 4.0, "hotspots": []}},
            )
    assert res.status_code == 200
    assert res.json()["source"] == "rule_based_fallback"
    assert fake_key not in res.text
    assert fake_key not in caplog.text
    assert "[REDACTED]" in caplog.text

    # 3. backend/.env.example must keep credential fields empty
    env_example = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
    kv = {}
    for line in env_example.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    assert kv.get("GEMINI_API_KEY") == ""
    assert kv.get("GEE_PROJECT") == ""
