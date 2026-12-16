"""Integration tests for all FastAPI endpoints, schemas, PNG tiles, and exports."""
from unittest.mock import AsyncMock, patch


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


def test_analyze_trend_seasonal_simulate_inspect_export_and_tiles(client):
    with (
        patch("app.routers.analysis.get_city_bbox", side_effect=lambda c: MOCK_CITY if "mumbai" in c.lower() else (MOCK_CITY_2 if "bengaluru" in c.lower() else None)),
        patch("app.routers.analysis.fetch_weather", new=AsyncMock(return_value=dict(MOCK_WX))),
        patch("app.services.satellite.fallback_provider.reverse_geocode", return_value="Bandra Kurla Complex"),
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

        # 8. Unknown city 404 & invalid params 422
        assert client.get("/api/analyze", params={"city": "NonexistentCityXYZ"}).status_code == 404
        assert client.get("/api/simulate", params={"city": "Mumbai", "greenPct": 999}).status_code == 422
        assert client.get("/api/analyze").status_code == 422
