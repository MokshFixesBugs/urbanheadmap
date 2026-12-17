"""Tests for humanized UHI narrative synthesis, vector PDF generation, and /api/export/pdf."""
from __future__ import annotations

import copy
import re
from unittest.mock import AsyncMock, patch

from app.services.gemini_service import build_rule_based_advisory
from app.services.pdf_report import _pdf_safe, build_uhi_pdf_report
from app.services.report_narrative import build_report_narrative, clean_advisory_prose, scan_for_slop
from app.services.satellite.fallback_provider import FallbackSatelliteProvider

MOCK_CITY = {
    "city": "Mumbai, Maharashtra, India",
    "display_name": "Mumbai, Maharashtra, India",
    "lat": 19.0760,
    "lng": 72.8777,
    "bbox": [18.88, 72.77, 19.27, 72.99],
    "city_area_km2": 996.4,
    "country_code": "IN",
}

MOCK_WX = {
    "available": True,
    "source": "Open-Meteo",
    "air_temp_c": 31.4,
    "apparent_temp_c": 36.2,
    "heat_index_c": 37.8,
    "relative_humidity_pct": 68.0,
    "wind_speed_kmh": 12.5,
    "heat_stress_level": "Extreme Caution",
    "surface_minus_air_c": 8.4,
    "timezone": "Asia/Kolkata",
    "forecast_7d": [
        {"date": "2026-12-16", "temp_max_c": 32.0, "temp_min_c": 24.0, "apparent_max_c": 36.0},
        {"date": "2026-12-17", "temp_max_c": 33.1, "temp_min_c": 24.5, "apparent_max_c": 37.2},
    ],
}


def _sample_bundle():
    provider = FallbackSatelliteProvider()
    analysis = provider.analyze_city(MOCK_CITY, resolve_names=False)
    analysis["weather"] = dict(MOCK_WX)
    analysis["mitigation"] = {
        "severity": "MODERATE",
        "intensity": analysis["uhi_intensity"],
        "oasis_effect": False,
        "strategies": [
            {
                "id": "urban_forests",
                "title": "Urban Forests & Street Tree Canopy",
                "description": "Expand contiguous shade corridors.",
                "lst_reduction": "2.0–4.0°C (surface)",
                "air_reduction": "0.8–1.8°C (2m air)",
                "difficulty": "Moderate",
                "timeframe": "Long-term (5–10 yrs)",
                "icon": "🌳",
                "type": "green",
                "relevance_reason": "Low mean NDVI indicates room for targeted street canopy.",
            }
        ],
    }
    trend = provider.get_historical_trend(MOCK_CITY)
    seasonal = provider.get_seasonal_data(MOCK_CITY, 2024)
    advisory = build_rule_based_advisory(MOCK_CITY["city"], analysis)
    return analysis, trend, seasonal, advisory


def _collect_narrative_text(narr: dict) -> str:
    parts = list(narr["executive_paragraphs"])
    for key in (
        "thermal_evolution_prose",
        "seasonal_prose",
        "morphology_prose",
        "regression_prose",
        "hotspot_intro_prose",
        "mitigation_prose",
        "data_mode_disclosure",
    ):
        if narr.get(key):
            parts.append(narr[key])
    for lbl, detail in narr.get("methodology_notes") or []:
        parts.extend([lbl, detail])
    adv = narr.get("cleaned_advisory") or {}
    if adv.get("summary"):
        parts.append(adv["summary"])
    for rec in adv.get("general_recommendations") or []:
        parts.append(rec)
    for h in adv.get("hotspot_advisories") or []:
        parts.append(h.get("reason", ""))
        parts.extend(h.get("immediate_actions") or [])
        parts.extend(h.get("infrastructure") or [])
        parts.extend(h.get("policy") or [])
    return "\n".join(parts)


def test_narrative_passes_anti_slop_scan_across_climate_profiles():
    analysis, trend, seasonal, advisory = _sample_bundle()

    # 1) Standard warm fallback city
    narr_fb = build_report_narrative(analysis, trend, seasonal, advisory)
    assert narr_fb["data_mode_disclosure"] is not None
    assert scan_for_slop(_collect_narrative_text(narr_fb)) == []

    # 2) Live GEE severe UHI city
    live = copy.deepcopy(analysis)
    live["provenance"]["data_mode"] = "live_gee"
    live["uhi_intensity"] = 6.15
    narr_live = build_report_narrative(live, trend, seasonal, advisory)
    assert narr_live["data_mode_disclosure"] is None
    assert narr_live["severity_badge"] == "CRITICAL UHI"
    assert scan_for_slop(_collect_narrative_text(narr_live)) == []

    # 3) Desert Oasis Cool Island (negative UHI)
    oasis = copy.deepcopy(live)
    oasis["uhi_intensity"] = -1.45
    oasis["urban_lst"] = 36.2
    oasis["rural_lst"] = 37.65
    oasis["regression"]["pearson_r"] = 0.12
    narr_oasis = build_report_narrative(oasis, trend, seasonal, advisory)
    assert narr_oasis["severity_badge"] == "URBAN COOL ISLAND"
    assert "cooler than" in narr_oasis["executive_paragraphs"][0].lower()
    assert scan_for_slop(_collect_narrative_text(narr_oasis)) == []

    # 4) Cooling decadal shift (negative decade_delta_c, like Bokaro)
    cooling = copy.deepcopy(live)
    cooling["tile_vis"]["decade_delta_c"] = -1.58
    cooling["tile_vis"]["baseline_lst"] = 33.72
    cooling["tile_vis"]["current_lst"] = 32.14
    narr_cool = build_report_narrative(cooling, None, None, advisory)
    assert "declined by 1.58°C" in narr_cool["executive_paragraphs"][1]
    assert scan_for_slop(_collect_narrative_text(narr_cool)) == []


def test_clean_advisory_prose_strips_cliches_and_emojis_while_preserving_metrics():
    raw = (
        "🔥 It is important to note that leveraging a holistic, robust approach "
        "in BKC (43.2°C, NDVI 0.11) cuts peak surface heat by 2.4°C. Moreover, shade helps."
    )
    cleaned = clean_advisory_prose(raw)
    assert "🔥" not in cleaned
    assert scan_for_slop(cleaned) == []
    assert "43.2°C" in cleaned
    assert "NDVI 0.11" in cleaned
    assert "2.4°C" in cleaned


def test_pdf_safe_sanitizes_non_winansi_glyphs():
    raw = "🔥 SRI ≥ 82 → 32.1°C Δ -1.58°C CO₂"
    safe = _pdf_safe(raw)
    assert "🔥" not in safe
    assert ">=" in safe
    assert "CO2" in safe
    safe.encode("cp1252")  # must not raise


def test_build_uhi_pdf_report_generates_multipage_vector_pdf():
    analysis, trend, seasonal, advisory = _sample_bundle()
    pdf_bytes = build_uhi_pdf_report(
        analysis,
        trend=trend,
        seasonal=seasonal,
        advisory=advisory,
        custom_simulation_inputs={"green_pct": 25.0, "roof_pct": 40.0, "water_pct": 10.0},
        fetch_remote_tiles=False,
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_bytes[-128:]
    assert len(pdf_bytes) > 20_000
    # Count ReportLab page objects
    page_count = len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))
    assert page_count >= 4


def test_export_pdf_endpoint_download_inline_and_validation(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    with (
        patch("app.routers.analysis.get_city_bbox", side_effect=lambda c: MOCK_CITY if "mumbai" in c.lower() else None),
        patch("app.routers.analysis.fetch_weather", new=AsyncMock(return_value=dict(MOCK_WX))),
        patch("app.services.satellite.fallback_provider.reverse_geocode", return_value="Bandra Kurla Complex"),
        patch("app.services.satellite.fallback_provider.reverse_geocode_with_meta", return_value=("Bandra Kurla Complex", False)),
        patch("app.services.pdf_report._fetch_tile_image", return_value=None),
    ):
        # Default attachment download
        res = client.get(
            "/api/export/pdf",
            params={"city": "Mumbai", "year": 2024, "green_pct": 20, "roof_pct": 30, "water_pct": 10},
        )
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/pdf"
        assert res.headers["content-disposition"] == 'attachment; filename="uhi_mumbai_report.pdf"'
        assert res.content.startswith(b"%PDF-")
        assert len(res.content) > 20_000

        # Inline preview disposition
        res_inline = client.get("/api/export/pdf", params={"city": "Mumbai", "inline": "true"})
        assert res_inline.status_code == 200
        assert res_inline.headers["content-disposition"].startswith("inline; filename=")

        # Graceful degradation when auxiliary trend/seasonal fail
        with (
            patch("app.routers.export.run_historical_trend", side_effect=RuntimeError("trend timeout")),
            patch("app.routers.export.run_seasonal_comparison", side_effect=RuntimeError("seasonal timeout")),
        ):
            res_deg = client.get("/api/export/pdf", params={"city": "Mumbai"})
            assert res_deg.status_code == 200
            assert res_deg.content.startswith(b"%PDF-")

        # Validation & 404 checks
        assert client.get("/api/export/pdf", params={"city": "UnknownCityXYZ"}).status_code == 404
        assert client.get("/api/export/pdf", params={"city": "Mumbai", "year": 2099}).status_code == 422
        assert client.get("/api/export/pdf", params={"city": "Mumbai", "green_pct": 999}).status_code == 422
        assert client.get("/api/export/pdf").status_code == 422
