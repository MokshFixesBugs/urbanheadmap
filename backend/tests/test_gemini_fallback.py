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
