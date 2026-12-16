"""Physics-calibrated UHI mitigation simulation & strategy ranking engine."""
from __future__ import annotations

import math


_STRATEGIES = {
    "urban_forests": {
        "id": "urban_forests",
        "title": "Urban Forests & Street Tree Canopy",
        "description": "Expand contiguous shade tree corridors along heat-vulnerable streets and transit hubs to block shortwave insolation and drive evapotranspiration.",
        "lst_reduction": "2.0–4.0°C (surface)",
        "air_reduction": "0.8–1.8°C (2m air)",
        "difficulty": "Moderate",
        "timeframe": "Long-term (5–10 yrs)",
        "icon": "🌳",
        "type": "green",
    },
    "cool_roofs": {
        "id": "cool_roofs",
        "title": "High-Albedo Cool Roofs (SRI ≥ 82)",
        "description": "Apply elastomeric solar-reflective coatings on commercial, industrial, and dense residential roofs to reflect 65–85% of incoming radiation.",
        "lst_reduction": "1.5–3.2°C (surface)",
        "air_reduction": "0.5–1.2°C (2m air)",
        "difficulty": "Easy",
        "timeframe": "Short-term (< 1 yr)",
        "icon": "🏠",
        "type": "infrastructure",
    },
    "cool_pavements": {
        "id": "cool_pavements",
        "title": "Cool & Permeable Pavements",
        "description": "Resurface dark asphalt arterials and parking lots with high-albedo or porous pavements to cut sensible heat storage and stormwater runoff.",
        "lst_reduction": "1.0–2.4°C (surface)",
        "air_reduction": "0.4–1.0°C (2m air)",
        "difficulty": "Moderate",
        "timeframe": "Medium-term (1–3 yrs)",
        "icon": "🛣️",
        "type": "infrastructure",
    },
    "green_roofs": {
        "id": "green_roofs",
        "title": "Vegetated Roofs & Living Facades",
        "description": "Convert flat concrete slabs in CBD and mid-rise districts into irrigated extensive green roofs for thermal insulation and latent cooling.",
        "lst_reduction": "1.4–2.8°C (surface)",
        "air_reduction": "0.5–1.1°C (2m air)",
        "difficulty": "Hard",
        "timeframe": "Medium-term (2–5 yrs)",
        "icon": "🏗️",
        "type": "green",
    },
    "water_features": {
        "id": "water_features",
        "title": "Blue-Green Corridors & Urban Wetlands",
        "description": "Restore urban water channels, bioswales, and shaded misting plazas to boost evaporative cooling (highest efficacy in dry/semi-arid climates).",
        "lst_reduction": "0.8–1.8°C (surface)",
        "air_reduction": "0.3–0.9°C (2m air)",
        "difficulty": "Moderate",
        "timeframe": "Medium-term (2–4 yrs)",
        "icon": "💧",
        "type": "water",
    },
    "urban_planning": {
        "id": "urban_planning",
        "title": "Ventilation Corridors & Canyon Geometry",
        "description": "Preserve sea-breeze and nocturnal katabatic wind corridors via step-back zoning and height-to-width ratio limits.",
        "lst_reduction": "0.6–1.5°C (surface)",
        "air_reduction": "0.4–1.0°C (nighttime)",
        "difficulty": "Hard",
        "timeframe": "Long-term (10+ yrs)",
        "icon": "🏙️",
        "type": "planning",
    },
    "green_energy": {
        "id": "green_energy",
        "title": "District Cooling & Waste-Heat Reduction",
        "description": "Transition HVAC exhausts, rooftop PV shading, and industrial combustion toward zero-waste-heat clean energy.",
        "lst_reduction": "0.4–1.1°C (surface)",
        "air_reduction": "0.3–0.8°C (2m air)",
        "difficulty": "Hard",
        "timeframe": "Long-term (5–10 yrs)",
        "icon": "☀️",
        "type": "energy",
    },
}


def get_mitigation_strategies(
    uhi_intensity: float,
    avg_ndvi: float = 0.20,
    avg_albedo: float = 0.16,
    exposed_pct: float = 15.0,
) -> dict:
    """Rank and tailor cooling strategies based on UHI intensity, vegetation, albedo, and exposure."""
    oasis = float(uhi_intensity) < 0.0
    if oasis:
        severity = "COOL_ISLAND"
    elif uhi_intensity > 5.0:
        severity = "CRITICAL"
    elif uhi_intensity >= 3.0:
        severity = "MODERATE"
    else:
        severity = "LOW"

    scores: dict[str, tuple[float, str]] = {
        "urban_forests": (
            (1.0 - max(0.0, min(0.6, avg_ndvi))) * 45.0 + max(0.0, uhi_intensity) * 4.0,
            f"City mean NDVI ({avg_ndvi:.2f}) leaves substantial canopy deficit for shade & evapotranspiration.",
        ),
        "cool_roofs": (
            (0.28 - min(0.28, avg_albedo)) * 120.0 + max(0.0, uhi_intensity) * 3.5,
            f"Mean shortwave albedo ({avg_albedo:.2f}) indicates high solar absorption on dark rooftops.",
        ),
        "cool_pavements": (
            (0.26 - min(0.26, avg_albedo)) * 90.0 + max(0.0, uhi_intensity) * 3.0,
            "Roadway asphalt drives daytime peak thermal storage and evening heat release.",
        ),
        "green_roofs": (
            (1.0 - max(0.0, min(0.6, avg_ndvi))) * 28.0 + exposed_pct * 0.4,
            f"Addresses dense built districts where {exposed_pct:.1f}% of residents face extreme LST.",
        ),
        "water_features": (
            20.0 + max(0.0, uhi_intensity) * 2.2,
            "Blue-green bioswales provide localized microclimate relief in heat-priority plazas.",
        ),
        "urban_planning": (
            18.0 + max(0.0, uhi_intensity) * 2.5,
            "Prevents nighttime canyon heat trapping and improves nocturnal convective flushing.",
        ),
        "green_energy": (
            14.0 + exposed_pct * 0.3,
            "Rooftop solar panels shade roof slabs while cutting anthropogenic HVAC waste heat.",
        ),
    }

    if oasis:
        scores["urban_planning"] = (55.0, "Preserves desert/arid microclimate balance while preventing localized hotspots.")
        scores["cool_roofs"] = (50.0, "Reduces peak midday building heat gain without increasing irrigation water demand.")

    ranked_keys = sorted(scores.keys(), key=lambda k: scores[k][0], reverse=True)
    strategies = [
        {**_STRATEGIES[k], "relevance_reason": scores[k][1]}
        for k in ranked_keys
    ]
    return {
        "severity": severity,
        "intensity": round(float(uhi_intensity), 2),
        "oasis_effect": oasis,
        "strategies": strategies,
    }


def simulate_mitigation(
    uhi_intensity: float,
    green_pct: float,
    roof_pct: float,
    water_pct: float,
    built_up_area_km2: float = 120.0,
    avg_ndvi: float = 0.20,
    relative_humidity_pct: float = 55.0,
) -> dict:
    """EPA Compendium / Santamouris diminishing-returns UHI mitigation simulation."""
    g = max(0.0, min(50.0, float(green_pct)))
    r = max(0.0, min(80.0, float(roof_pct)))
    w = max(0.0, min(30.0, float(water_pct)))
    built_km2 = max(1.0, float(built_up_area_km2 or 120.0))

    veg_deficit_factor = max(0.65, min(1.25, 1.15 - float(avg_ndvi)))
    humidity_factor = max(0.55, min(1.15, 1.25 - 0.007 * float(relative_humidity_pct)))

    dt_green = 2.8 * (1.0 - math.exp(-0.032 * g)) * veg_deficit_factor
    dt_roof = 2.0 * (1.0 - math.exp(-0.022 * r))
    dt_water = 1.2 * (1.0 - math.exp(-0.045 * w)) * humidity_factor

    raw_drop = dt_green + dt_roof + dt_water
    max_physical_drop = min(max(abs(float(uhi_intensity)) * 1.15, 4.5), 6.5)
    lst_drop = round(min(raw_drop, max_physical_drop), 2)

    # Surface-to-canopy air attenuation factor (~0.42 from Santamouris / WRF-UCM studies)
    air_temp_drop = round(lst_drop * 0.42, 2)

    if float(uhi_intensity) >= 0.0:
        new_uhi = round(max(0.0, float(uhi_intensity) - lst_drop), 2)
    else:
        new_uhi = round(float(uhi_intensity) - lst_drop * 0.3, 2)

    # i-Tree urban forest sequestration (~9.2 t CO2 / ha / yr) scaled to actual city built-up area
    added_green_area_ha = round((built_km2 * (g / 100.0)) * 100.0, 1)
    carbon_offset = round(added_green_area_ha * 9.2, 1)

    cooling_energy_savings_pct = round(
        min(28.0, (1.0 - math.exp(-0.025 * g)) * 13.0 + (1.0 - math.exp(-0.020 * r)) * 12.0 + w * 0.12),
        1,
    )

    return {
        "lst_drop": lst_drop,
        "new_uhi": new_uhi,
        "carbon_offset": carbon_offset,
        "air_temp_drop": air_temp_drop,
        "cooling_energy_savings_pct": cooling_energy_savings_pct,
        "added_green_area_ha": added_green_area_ha,
        "built_up_area_km2": round(built_km2, 1),
        "humidity_factor": round(humidity_factor, 2),
        "methodology_note": (
            f"Exponential diminishing-returns model calibrated to {built_km2:.1f} km² urban footprint, "
            f"NDVI={avg_ndvi:.2f}, and RH={relative_humidity_pct:.0f}% (i-Tree 9.2 t CO₂/ha/yr)."
        ),
        "inputs": {"green_pct": g, "roof_pct": r, "water_pct": w},
    }
