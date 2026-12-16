"""Unit tests for USGS C2 L2 formulas, Heat Index, OLS regression, NMS, seasons, and mitigation."""
from app.services.analytics import (
    classify_severity_tier,
    compute_heat_risk_score,
    compute_linear_warming_trend,
    compute_ndvi_lst_regression,
    deduplicate_hotspots_nms,
    get_climate_seasons,
    haversine_km,
    normalize_land_cover,
)
from app.services.geocoding import compute_geodesic_bbox
from app.services.mitigation_engine import get_mitigation_strategies, simulate_mitigation
from app.services.weather import classify_heat_stress, compute_rothfusz_heat_index_c


def test_usgs_c2_l2_st_b10_conversion():
    # DN=45000 -> 45000 * 0.00341802 + 149.0 = 302.8109 K -> 29.6609 C
    kelvin = 45000 * 0.00341802 + 149.0
    celsius = round(kelvin - 273.15, 2)
    assert celsius == 29.66


def test_liang_albedo_bounds_and_reflectance_scaling():
    # Reflectance DN=12000 -> 12000 * 0.0000275 - 0.2 = 0.13
    rho = 12000 * 0.0000275 - 0.2
    assert round(rho, 4) == 0.13
    albedo = 0.356 * rho + 0.130 * rho + 0.373 * rho + 0.085 * rho + 0.072 * rho - 0.0018
    assert 0.0 <= albedo <= 1.0


def test_rothfusz_heat_index_and_stress_levels():
    hi = compute_rothfusz_heat_index_c(34.0, 75.0)
    assert hi > 43.0  # humid 34C feels far hotter than 34C
    assert classify_heat_stress(hi) in ("Danger", "Extreme Danger")
    assert classify_heat_stress(24.0) == "Normal"


def test_ndvi_lst_ols_regression_and_interpretation():
    pts = [{"ndvi": x / 10.0, "lst": 44.0 - 12.0 * (x / 10.0)} for x in range(1, 8)]
    reg = compute_ndvi_lst_regression(pts)
    assert reg["pearson_r"] < -0.99
    assert reg["r_squared"] > 0.98
    assert reg["slope_per_0_1_ndvi"] == -1.2
    assert "Strong vegetative cooling" in reg["interpretation"]


def test_warming_trend_decade_rate():
    pts = [{"year": 2015 + i, "urban": 35.0 + 0.15 * i} for i in range(10)]
    rate, p_val = compute_linear_warming_trend(pts)
    assert rate == 1.5
    assert p_val < 0.001


def test_spatial_nms_separates_hotspots():
    bbox = [18.9, 72.75, 19.25, 73.05]
    candidates = [
        {"lat": 19.0760, "lng": 72.8777, "lst": 47.0},
        {"lat": 19.0765, "lng": 72.8780, "lst": 46.9},  # ~60m away -> suppressed
        {"lat": 19.1600, "lng": 72.9500, "lst": 46.2},  # >11km away -> kept
    ]
    selected = deduplicate_hotspots_nms(candidates, bbox, top_k=5)
    assert len(selected) == 2
    assert haversine_km(selected[0]["lat"], selected[0]["lng"], selected[1]["lat"], selected[1]["lng"]) > 1.5


def test_land_cover_sums_to_100():
    norm = normalize_land_cover({"Built-up": 4123.4, "Vegetation": 2211.2, "Water": 533.9, "Bare Soil": 811.7, "Mixed": 120.3})
    assert round(sum(norm.values()), 1) == 100.0
    assert all(v >= 0.0 for v in norm.values())


def test_climate_seasons_are_hemisphere_aware():
    r1, s1 = get_climate_seasons(19.07, 72.87, 2024)
    assert r1 == "Tropical Monsoon"
    assert [x["season"] for x in s1] == ["Summer", "Monsoon", "Autumn", "Winter"]

    r2, s2 = get_climate_seasons(-33.86, 151.20, 2024)
    assert r2 == "Southern Hemisphere"
    assert s2[0]["start"] == "2023-12-01"

    r3, s3 = get_climate_seasons(51.50, -0.12, 2024)
    assert r3 == "Northern Hemisphere"
    assert [x["season"] for x in s3] == ["Spring", "Summer", "Autumn", "Winter"]


def test_geodesic_bbox_corrects_high_latitudes():
    bbox_eq, area_eq = compute_geodesic_bbox(1.35, 103.8, 0.0, 102.0, 3.0, 105.0)
    bbox_hi, area_hi = compute_geodesic_bbox(60.17, 24.94, 58.0, 22.0, 62.0, 27.0)
    # High latitude longitude span must be wider in degrees to match ~70km physical width
    assert (bbox_hi[3] - bbox_hi[1]) > (bbox_eq[3] - bbox_eq[1]) * 1.5
    assert 4000.0 <= area_hi <= 5200.0


def test_mitigation_diminishing_returns_and_area_scaling():
    sim_small = simulate_mitigation(4.5, green_pct=25, roof_pct=30, water_pct=10, built_up_area_km2=50.0, relative_humidity_pct=30.0)
    sim_large = simulate_mitigation(4.5, green_pct=25, roof_pct=30, water_pct=10, built_up_area_km2=250.0, relative_humidity_pct=85.0)
    assert sim_small["lst_drop"] > 0
    assert sim_small["air_temp_drop"] < sim_small["lst_drop"]
    assert sim_large["carbon_offset"] == round(sim_small["carbon_offset"] * 5.0, 1)
    assert sim_small["humidity_factor"] > sim_large["humidity_factor"]

    oasis_plan = get_mitigation_strategies(-0.6, avg_ndvi=0.18, avg_albedo=0.22, exposed_pct=12.0)
    assert oasis_plan["severity"] == "COOL_ISLAND"
    assert oasis_plan["oasis_effect"] is True


def test_severity_tier_and_risk_score():
    assert classify_severity_tier(6.1) == (5, "Extreme")
    assert classify_severity_tier(0.4) == (1, "Moderate")
    assert 0.0 <= compute_heat_risk_score(4.5, 15000.0, 0.1) <= 100.0
