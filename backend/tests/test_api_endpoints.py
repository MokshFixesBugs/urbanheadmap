"""Integration tests for all FastAPI endpoints, schemas, PNG tiles, SSE, rate limits, and exports."""
import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


MOCK_CITY = {
    "city": "Mumbai, Maharashtra, India",
    "display_name": "Mumbai, Maharashtra, India",
    "lat": 19.0760,
    "lng": 72.8777,
    "bbox": [18.88, 72.77, 19.27, 72.99],
    "city_area_km2": 996.4,
    "country_code": "IN",
}

MOCK_CITY_2 = {
    "city": "Bengaluru, Karnataka, India",
    "display_name": "Bengaluru, Karnataka, India",
    "lat": 12.9716,
    "lng": 77.5946,
    "bbox": [12.82, 77.45, 13.12, 77.74],
    "city_area_km2": 1044.2,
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
    "surface_minus_air_c": None,
    "timezone": "Asia/Kolkata",
    "forecast_7d": [
        {"date": "2026-12-16", "temp_max_c": 32.0, "temp_min_c": 24.0, "apparent_max_c": 36.0}
    ],
}


def test_health_endpoint(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["data_mode"] == "fallback_demo"
    assert "cache" in body
    assert "db_path" not in body["cache"]


def test_analyze_trend_seasonal_simulate_inspect_export_and_tiles(client):
    with (
        patch("app.routers.analysis.get_city_bbox", side_effect=lambda c: MOCK_CITY if "mumbai" in c.lower() else (MOCK_CITY_2 if "bengaluru" in c.lower() else None)),
        patch("app.routers.analysis.fetch_weather", new=AsyncMock(return_value=dict(MOCK_WX))),
        patch("app.services.satellite.fallback_provider.reverse_geocode", return_value="Bandra Kurla Complex"),
        patch("app.services.satellite.fallback_provider.reverse_geocode_with_meta", return_value=("Bandra Kurla Complex", False)),
    ):
        # 1. Analyze
        r = client.get("/api/analyze", params={"city": "Mumbai"})
        assert r.status_code == 200
        data = r.json()
        # Backwards compatible keys
        for k in ("city", "lat", "lng", "bbox", "uhi_intensity", "urban_lst", "rural_lst", "peak_lst", "avg_ndvi", "hotspot_count", "zone_stats", "land_cover", "hotspots", "scatter", "tile_urls", "mitigation"):
            assert k in data
        # New industrial keys
        assert data["provenance"]["data_mode"] == "fallback_demo"
        assert round(sum(data["land_cover"].values()), 1) == 100.0
        assert data["weather"]["heat_stress_level"] == "Extreme Caution"
        assert data["regression"]["sample_count"] == 200
        assert data["population_exposure"]["total_population"] > 0

        # 2. Fallback PNG tile endpoint
        tile_url = data["tile_urls"]["lst_tile_url"].replace("{z}", "11").replace("{x}", "1438").replace("{y}", "913")
        tr = client.get(tile_url)
        assert tr.status_code == 200
        assert tr.headers["content-type"] == "image/png"
        assert tr.content[:8] == b"\x89PNG\r\n\x1a\n"

        # 3. Inspect pixel
        ir = client.get("/api/inspect", params={"city": "Mumbai", "lat": 19.076, "lng": 72.8777})
        assert ir.status_code == 200
        assert ir.json()["lst"] > 0

        # 4. Simulate (reads cached city without recomputing)
        sr = client.get("/api/simulate", params={"city": "Mumbai", "greenPct": 20, "roofPct": 30, "waterPct": 10})
        assert sr.status_code == 200
        sim = sr.json()
        assert sim["lst_drop"] > 0
        assert sim["air_temp_drop"] > 0
        assert sim["carbon_offset"] > 0

        # 5. Trend & Seasonal
        tr_res = client.get("/api/trend", params={"city": "Mumbai"})
        assert tr_res.status_code == 200
        assert len(tr_res.json()["trend"]) >= 10
        assert tr_res.json()["warming_rate_per_decade_c"] is not None

        se_res = client.get("/api/seasonal", params={"city": "Mumbai", "year": 2024})
        assert se_res.status_code == 200
        assert se_res.json()["climate_regime"] == "Tropical Monsoon"
        assert len(se_res.json()["seasons"]) == 4

        # 6. Compare
        cmp_res = client.get("/api/compare", params={"city1": "Mumbai", "city2": "Bengaluru"})
        assert cmp_res.status_code == 200
        assert "city1" in cmp_res.json() and "city2" in cmp_res.json()

        # 7. Exports
        geo_res = client.get("/api/export/geojson", params={"city": "Mumbai"})
        assert geo_res.status_code == 200
        assert geo_res.json()["type"] == "FeatureCollection"

        csv_res = client.get("/api/export/csv", params={"city": "Mumbai"})
        assert csv_res.status_code == 200
        assert "SUMMARY" in csv_res.text and "HOTSPOT" in csv_res.text

        # 8. Unknown city 404 & invalid params 422 & tile bounds
        assert client.get("/api/analyze", params={"city": "NonexistentCityXYZ"}).status_code == 404
        assert client.get("/api/simulate", params={"city": "Mumbai", "greenPct": 999}).status_code == 422
        assert client.get("/api/analyze").status_code == 422
        assert client.get("/api/seasonal", params={"city": "Mumbai", "year": 2099}).status_code == 422
        assert client.get("/api/tiles/fallback/mumbai/lst/25/0/0.png").status_code == 400
        assert client.get("/api/tiles/fallback/mumbai/lst/2/99/0.png").status_code == 400
        assert client.get("/api/tiles/fallback/BAD_KEY!/lst/2/0/0.png").status_code == 400
        assert client.get("/api/tiles/fallback/mumbai/unknown_layer/2/0/0.png").status_code == 404


def test_sse_stream_and_geocoding_503(client):
    from app.services.geocoding import GeocodingUnavailableError

    with (
        patch("app.routers.analysis.get_city_bbox", return_value=MOCK_CITY),
        patch("app.routers.analysis.fetch_weather", new=AsyncMock(return_value=dict(MOCK_WX))),
        patch("app.services.satellite.fallback_provider.reverse_geocode", return_value="Core"),
        patch("app.services.satellite.fallback_provider.reverse_geocode_with_meta", return_value=("Core", False)),
    ):
        res = client.get("/api/analyze/stream", params={"city": "Mumbai"})
        assert res.status_code == 200
        events = [
            json.loads(line[5:].strip())
            for line in res.text.splitlines()
            if line.startswith("data:")
        ]
        assert events
        assert any(e.get("stage") == "complete" and e.get("percent") == 100 for e in events)
        assert events[-1]["city"] == MOCK_CITY["display_name"]

    with patch("app.routers.analysis.get_city_bbox", side_effect=GeocodingUnavailableError("timeout")):
        r503 = client.get("/api/analyze", params={"city": "Anywhere"})
        assert r503.status_code == 503
        sse_err = client.get("/api/analyze/stream", params={"city": "Anywhere"})
        assert sse_err.status_code == 200
        err_events = [
            json.loads(line[5:].strip())
            for line in sse_err.text.splitlines()
            if line.startswith("data:")
        ]
        assert err_events[-1]["error"] == "timeout"
        assert err_events[-1]["code"] == 503


def test_csv_export_neutralizes_formula_injection(client):
    from app.routers.export import _csv_safe

    assert _csv_safe("=CMD()") == "'=CMD()"
    assert _csv_safe("+SUM(1,1)") == "'+SUM(1,1)"
    assert _csv_safe("-2+3") == "'-2+3"
    assert _csv_safe("@IMPORT()") == "'@IMPORT()"

    formula_city = dict(MOCK_CITY, city="=CMD()", display_name="=CMD()")
    with (
        patch("app.routers.analysis.get_city_bbox", return_value=formula_city),
        patch("app.routers.analysis.fetch_weather", new=AsyncMock(return_value=dict(MOCK_WX))),
        patch("app.services.satellite.fallback_provider.reverse_geocode", return_value="BKC"),
        patch("app.services.satellite.fallback_provider.reverse_geocode_with_meta", return_value=("BKC", False)),
    ):
        csv_res = client.get("/api/export/csv", params={"city": "=CMD()"})
    assert csv_res.status_code == 200
    assert "'=CMD()" in csv_res.text


def test_rate_limit_429_preserves_cors_and_health_is_exempt(monkeypatch, tmp_path):
    from app.config import get_settings
    from app.limiter import limiter
    from app.main import create_app

    monkeypatch.setenv("DATA_MODE", "fallback")
    monkeypatch.setenv("CACHE_DB_PATH", str(tmp_path / "rl.db"))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    get_settings.cache_clear()
    limiter._storage.reset()

    rl_app = create_app()
    with TestClient(rl_app) as rl_client:
        with patch("app.routers.analysis.get_city_bbox", return_value=None):
            statuses = []
            last_resp = None
            for i in range(25):
                resp = rl_client.get(
                    "/api/compare",
                    params={"city1": f"MissingCity{i}", "city2": "OtherCity"},
                    headers={"Origin": "http://localhost:5173"},
                )
                statuses.append(resp.status_code)
                last_resp = resp
                if resp.status_code == 429:
                    break
            assert 429 in statuses
            assert last_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

        # /api/health is exempt from rate limits
        for _ in range(30):
            assert rl_client.get("/api/health").status_code == 200

    limiter._storage.reset()
    get_settings.cache_clear()
