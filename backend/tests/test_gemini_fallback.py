"""Tests for Gemini AI advisory structured schema & deterministic rule-based fallback."""
from app.services.gemini_service import build_rule_based_advisory, get_cooling_advisory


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


def test_secret_redaction_and_env_hygiene(client, monkeypatch, caplog):
    from pathlib import Path
    from unittest.mock import MagicMock, patch
    from app.config import get_settings

    fake_key = "test-fake-gemini-secret-key-000000"
    fake_proj = "secret-gcp-project-999999"
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    monkeypatch.setenv("GEE_PROJECT", fake_proj)
    monkeypatch.setenv("DATA_MODE", "fallback")
    get_settings.cache_clear()

    health = client.get("/api/health")
    assert health.status_code == 200
    assert fake_key not in health.text
    assert fake_proj not in health.text

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError(
        f"upstream error at https://generativelanguage.googleapis.com/v1/models?key={fake_key}"
    )
    caplog.clear()
    with caplog.at_level("WARNING", logger="uhi.gemini"):
        with patch("google.genai.Client", return_value=mock_client):
            res = client.post(
                "/api/suggest",
                json={"city": "Delhi", "data": {"uhi_intensity": 4.0, "hotspots": []}},
            )
    assert res.status_code == 200
    assert fake_key not in res.text
    assert fake_key not in caplog.text
    assert "[REDACTED]" in caplog.text

    env_example = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
    kv = {}
    for line in env_example.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    assert kv.get("GEMINI_API_KEY") == ""
    assert kv.get("GEE_PROJECT") == ""
