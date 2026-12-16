"""Humanized, evidence-grounded narrative builder for UHI assessment reports.

Produces direct, concrete urban-climatology prose tied strictly to observed
city telemetry, with automated anti-AI-slop lexicon checking and sanitization.
"""
from __future__ import annotations

import re
from typing import Any, Optional

SLOP_TOKENS: tuple[str, ...] = (
    "rapidly evolving",
    "when it comes to",
    "it is important to note",
    "it's important to note",
    "let's dive",
    "game-changing",
    "revolutionary",
    "cutting-edge",
    "unlock the potential",
    "take it to the next level",
    "seamless",
    "seamlessly",
    "robust",
    "holistic",
    "delve",
    "leverage",
    "leveraging",
    "foster",
    "tapestry",
    "vibrant landscape",
    "testament to",
    "pivotal role",
    "underscoring its",
    "highlighting the need",
    "cementing its",
    "moreover,",
    "furthermore,",
    "additionally,",
    "in conclusion,",
    "not just ",
    "the result?",
    "certainly!",
    "i hope this helps",
)

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE00-\U0000FE0F"
    "\U0000200D"
    "]+",
    flags=re.UNICODE,
)

_LEAD_FILLER_RE = re.compile(
    r"^(?:in today's rapidly evolving [^,.]+,\s*|"
    r"it is important to note that\s*|"
    r"it's important to note that\s*|"
    r"when it comes to [^,.]+,\s*|"
    r"overall,\s*it is clear that\s*|"
    r"moreover,\s*|furthermore,\s*|additionally,\s*)",
    flags=re.IGNORECASE,
)

_INLINE_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bleveraging\b", re.IGNORECASE), "using"),
    (re.compile(r"\bleverage\b", re.IGNORECASE), "use"),
    (re.compile(r"\bholistic\b", re.IGNORECASE), "city-wide"),
    (re.compile(r"\brobust\b", re.IGNORECASE), "durable"),
    (re.compile(r"\bseamlessly\b", re.IGNORECASE), "directly"),
    (re.compile(r"\bseamless\b", re.IGNORECASE), "direct"),
    (re.compile(r"\bfostering\b", re.IGNORECASE), "supporting"),
    (re.compile(r"\bfoster\b", re.IGNORECASE), "support"),
    (re.compile(r"\bcutting-edge\b", re.IGNORECASE), "modern"),
    (re.compile(r"\bgame-changing\b", re.IGNORECASE), "high-impact"),
    (re.compile(r"\brevolutionary\b", re.IGNORECASE), "major"),
    (re.compile(r"\bpivotal role\b", re.IGNORECASE), "central role"),
    (re.compile(r"\bmoreover,\s*", re.IGNORECASE), ""),
    (re.compile(r"\bfurthermore,\s*", re.IGNORECASE), ""),
    (re.compile(r"\badditionally,\s*", re.IGNORECASE), ""),
    (re.compile(r"\bin conclusion,\s*", re.IGNORECASE), ""),
)


def scan_for_slop(text: str) -> list[str]:
    """Return any residual AI-slop warning tokens found in prose."""
    lower = (text or "").lower()
    return [tok for tok in SLOP_TOKENS if tok in lower]


def strip_emojis(text: str) -> str:
    """Remove decorative emojis and collapse stray whitespace."""
    cleaned = _EMOJI_RE.sub("", str(text or ""))
    return re.sub(r"\s+", " ", cleaned).strip()


def clean_advisory_prose(text: Optional[str]) -> str:
    """Clean external/AI advisory text into direct, print-safe technical prose."""
    if not text:
        return ""
    cleaned = strip_emojis(text)
    cleaned = _LEAD_FILLER_RE.sub("", cleaned)
    for pattern, repl in _INLINE_REPLACEMENTS:
        cleaned = pattern.sub(repl, cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def _short_city_name(display_name: str) -> str:
    parts = [p.strip() for p in (display_name or "").split(",") if p.strip()]
    if not parts:
        return "Selected City"
    return parts[0]


def _fmt_signed(val: float, decimals: int = 2) -> str:
    return f"{val:+.{decimals}f}"


def _severity_descriptor(uhi: float) -> tuple[str, str]:
    if uhi < 0.0:
        return "URBAN COOL ISLAND", "cooler than"
    if uhi > 5.0:
        return "CRITICAL UHI", "substantially warmer than"
    if uhi >= 3.0:
        return "MODERATE UHI", "markedly warmer than"
    return "LOW UHI", "mildly warmer than"


def build_report_narrative(
    analysis: dict[str, Any],
    trend: Optional[dict[str, Any]] = None,
    seasonal: Optional[dict[str, Any]] = None,
    advisory: Optional[dict[str, Any]] = None,
    custom_simulation: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Assemble structured, humanized analytical copy grounded in city telemetry."""
    full_city = strip_emojis(analysis.get("city") or "Target City")
    short_city = _short_city_name(full_city)

    uhi = float(analysis.get("uhi_intensity") or 0.0)
    urban_lst = float(analysis.get("urban_lst") or 0.0)
    rural_lst = float(analysis.get("rural_lst") or 0.0)
    peak_lst = float(analysis.get("peak_lst") or 0.0)
    p90_lst = float(analysis.get("p90_lst") or 0.0)
    avg_ndvi = float(analysis.get("avg_ndvi") or 0.0)
    avg_albedo = float(analysis.get("avg_albedo") or 0.0)

    diurnal = analysis.get("diurnal") or {}
    night_uhi = diurnal.get("night_uhi_intensity")
    night_u = diurnal.get("night_urban_lst")
    night_r = diurnal.get("night_rural_lst")

    pop = analysis.get("population_exposure") or {}
    total_pop = int(pop.get("total_population") or 0)
    exposed_pop = int(pop.get("exposed_extreme_pop") or 0)
    exposed_pct = float(pop.get("exposed_pct") or 0.0)
    mean_height = float(pop.get("mean_building_height_m") or 0.0)
    pop_density = float(pop.get("mean_pop_density_km2") or 0.0)

    prov = analysis.get("provenance") or {}
    is_live = prov.get("data_mode") == "live_gee"
    date_start = prov.get("date_start") or ""
    date_end = prov.get("date_end") or ""
    scene_count = int(prov.get("scene_count") or 0)
    city_area = float(prov.get("city_area_km2") or 0.0)
    built_area = float(prov.get("built_up_area_km2") or 0.0)
    st_qa = float(prov.get("lst_uncertainty_c") or 1.3)

    tvis = analysis.get("tile_vis") or {}
    before_period = tvis.get("before_period") or "2015-2017"
    after_period = tvis.get("after_period") or "Current"
    baseline_lst = tvis.get("baseline_lst")
    current_lst = tvis.get("current_lst")
    decade_delta = tvis.get("decade_delta_c")

    weather = analysis.get("weather") or {}
    zone_stats = analysis.get("zone_stats") or {}
    land_cover = analysis.get("land_cover") or {}
    hotspots = analysis.get("hotspots") or []
    regression = analysis.get("regression") or {}

    severity_badge, temp_phrase = _severity_descriptor(uhi)

    # --- Executive Summary (2 tight, factual paragraphs) ---
    if uhi <= -0.25:
        p1_lead = (
            f"Built-up districts in {short_city} averaged {urban_lst:.2f}°C during daytime satellite "
            f"overpasses ({date_start} to {date_end}), running {abs(uhi):.2f}°C cooler than the "
            f"elevation-matched rural ring ({rural_lst:.2f}°C). This daytime cool-island pattern "
            f"typically occurs where irrigated urban vegetation and shaded streets sit lower in "
            f"radiant temperature than bare or dry surrounding land."
        )
    elif uhi < 0.25:
        p1_lead = (
            f"Built-up districts in {short_city} averaged {urban_lst:.2f}°C across {scene_count} "
            f"cloud-screened Landsat scenes ({date_start} to {date_end}), closely matching the "
            f"elevation-matched rural ring ({rural_lst:.2f}°C, daytime differential {uhi:+.2f}°C). "
            f"City-wide parity masks sharp intra-urban extremes, with dense paved and industrial "
            f"pockets reaching {peak_lst:.1f}°C and the top decile exceeding {p90_lst:.1f}°C."
        )
    else:
        p1_lead = (
            f"Built-up districts in {short_city} averaged {urban_lst:.2f}°C across {scene_count} "
            f"cloud-screened Landsat scenes ({date_start} to {date_end}), sitting {uhi:+.2f}°C "
            f"above the elevation-matched rural reference ({rural_lst:.2f}°C). That places the "
            f"city {temp_phrase} its surrounding non-urban buffer, with localized surface peaks "
            f"reaching {peak_lst:.1f}°C and the top decile of urban pixels exceeding {p90_lst:.1f}°C."
        )

    p1_tail_parts: list[str] = []
    if night_uhi is not None:
        if float(night_uhi) > 0:
            p1_tail_parts.append(
                f"After sunset, MODIS observations still measure a {float(night_uhi):+.2f}°C "
                f"nighttime surface differential"
                + (
                    f" ({float(night_u):.1f}°C urban vs. {float(night_r):.1f}°C rural),"
                    if night_u is not None and night_r is not None
                    else ","
                )
                + " showing that built materials release stored daytime heat well into the night."
            )
        else:
            p1_tail_parts.append(
                f"MODIS nighttime observations record a {float(night_uhi):+.2f}°C urban-rural "
                f"differential, indicating rapid nocturnal radiative cooling after sunset."
            )
    if weather.get("available") and weather.get("air_temp_c") is not None:
        air_t = float(weather["air_temp_c"])
        hi_t = weather.get("heat_index_c") or weather.get("apparent_temp_c")
        offset = weather.get("surface_minus_air_c")
        stress = weather.get("heat_stress_level") or "Unknown"
        wx_clause = (
            f"Ambient station-equivalent weather at report generation registered {air_t:.1f}°C "
            f"air temperature"
        )
        if hi_t is not None:
            wx_clause += f" (Rothfusz Heat Index {float(hi_t):.1f}°C, NWS category: {stress})"
        if offset is not None:
            wx_clause += f", with satellite skin temperature running {float(offset):+.1f}°C relative to 2 m shaded air."
        else:
            wx_clause += "."
        p1_tail_parts.append(wx_clause)

    exec_p1 = " ".join([p1_lead] + p1_tail_parts)

    p2_parts: list[str] = []
    if total_pop > 0:
        p2_parts.append(
            f"Roughly {exposed_pop:,} residents ({exposed_pct:.1f}% of the estimated {total_pop:,} "
            f"inhabitants inside the {city_area:.0f} km² study box) live within extreme-heat pixels "
            f"above {p90_lst:.1f}°C."
        )
    p2_parts.append(
        f"Mean vegetation cover stands at NDVI {avg_ndvi:.3f} alongside a shortwave broadband "
        f"albedo of {avg_albedo:.3f}, meaning urban roofs and pavements absorb roughly "
        f"{(1.0 - avg_albedo) * 100.0:.0f}% of incoming solar radiation."
    )
    if decade_delta is not None and baseline_lst is not None and current_lst is not None:
        d_val = float(decade_delta)
        if abs(d_val) < 0.15:
            p2_parts.append(
                f"Compared with the {before_period} Landsat baseline ({float(baseline_lst):.2f}°C), "
                f"mean urban surface temperature changed minimally ({d_val:+.2f}°C to {float(current_lst):.2f}°C)."
            )
        elif d_val > 0:
            p2_parts.append(
                f"Relative to the {before_period} Landsat baseline ({float(baseline_lst):.2f}°C), "
                f"mean urban surface temperature rose by {d_val:+.2f}°C to {float(current_lst):.2f}°C."
            )
        else:
            p2_parts.append(
                f"Relative to the {before_period} Landsat baseline ({float(baseline_lst):.2f}°C), "
                f"mean urban surface temperature declined by {abs(d_val):.2f}°C to {float(current_lst):.2f}°C, "
                f"though localized industrial and dense built pockets still reach {peak_lst:.1f}°C."
            )

    adv_summary = clean_advisory_prose((advisory or {}).get("summary"))
    if adv_summary and len(p2_parts) < 3:
        p2_parts.append(adv_summary)

    exec_p2 = " ".join(p2_parts)

    # --- Multi-Decade & Trend Prose ---
    trend_points = [pt for pt in ((trend or {}).get("trend") or []) if pt.get("urban") is not None]
    rate = (trend or {}).get("warming_rate_per_decade_c")
    trend_p = (trend or {}).get("p_value")
    season_window = (trend or {}).get("season_window") or "peak summer window"

    if trend_points and rate is not None:
        years = [int(pt["year"]) for pt in trend_points]
        first_y, last_y = min(years), max(years)
        rate_f = float(rate)
        sig_note = ""
        if trend_p is not None:
            p_f = float(trend_p)
            if p_f < 0.05:
                sig_note = f" (statistically significant at p = {p_f:.3f})"
            else:
                sig_note = (
                    f" (p = {p_f:.3f}, which does not clear the 0.05 significance threshold due to "
                    f"inter-annual weather variability)"
                )
        direction = "warmed" if rate_f > 0.05 else ("cooled" if rate_f < -0.05 else "remained nearly flat")
        last_pt = trend_points[-1]
        gap_note = ""
        if last_pt.get("urban") is not None and last_pt.get("green") is not None:
            gap = float(last_pt["urban"]) - float(last_pt["green"])
            gap_note = (
                f" In {last_pt['year']}, built-up pixels averaged {gap:+.2f}°C relative to "
                f"contiguous green canopy ({float(last_pt['urban']):.1f}°C vs. {float(last_pt['green']):.1f}°C)."
            )
        thermal_evolution_prose = (
            f"Peak-season Landsat composites sampled over {season_window} from {first_y} to {last_y} "
            f"show that {short_city}'s built-up surface temperatures {direction} at an ordinary least-squares "
            f"rate of {rate_f:+.2f}°C per decade{sig_note}.{gap_note}"
        )
    elif decade_delta is not None and baseline_lst is not None and current_lst is not None:
        thermal_evolution_prose = (
            f"Comparing the {before_period} Landsat 8 baseline ({float(baseline_lst):.2f}°C) against "
            f"the {after_period} composite ({float(current_lst):.2f}°C) on a matched thermal color "
            f"stretch yields an urban mean shift of {float(decade_delta):+.2f}°C."
        )
    else:
        thermal_evolution_prose = (
            "Multi-year trend observations were unavailable for this report snapshot; baseline and "
            "current period comparisons rely on the primary composite window."
        )

    # --- Seasonal Cycle Prose ---
    seasons_list = (seasonal or {}).get("seasons") or []
    valid_seasons = [s for s in seasons_list if s.get("lst") is not None]
    regime = (seasonal or {}).get("climate_regime") or "local climate regime"
    season_year = (seasonal or {}).get("year")
    if valid_seasons:
        hottest_s = max(valid_seasons, key=lambda s: float(s["lst"]))
        coolest_s = min(valid_seasons, key=lambda s: float(s["lst"]))
        amp = float(hottest_s["lst"]) - float(coolest_s["lst"])
        missing_names = [s["season"] for s in seasons_list if s.get("lst") is None]
        peak_suhi_s = max(
            (s for s in valid_seasons if s.get("uhi_intensity") is not None),
            key=lambda s: float(s["uhi_intensity"]),
            default=None,
        )
        s_parts = [
            f"Under the {regime} calendar ({season_year or 'selected year'}), urban surface temperature "
            f"peaked in {hottest_s['season']} at {float(hottest_s['lst']):.2f}°C and reached its "
            f"annual low in {coolest_s['season']} at {float(coolest_s['lst']):.2f}°C, an intra-annual "
            f"swing of {amp:.2f}°C."
        ]
        if peak_suhi_s is not None:
            s_parts.append(
                f"The widest urban-rural contrast occurred during {peak_suhi_s['season']} "
                f"({float(peak_suhi_s['uhi_intensity']):+.2f}°C SUHI, mean NDVI "
                f"{float(peak_suhi_s['ndvi']):.3f})."
                if peak_suhi_s.get("ndvi") is not None
                else f"The widest urban-rural contrast occurred during {peak_suhi_s['season']} "
                f"({float(peak_suhi_s['uhi_intensity']):+.2f}°C SUHI)."
            )
        if missing_names:
            s_parts.append(
                f"Clear-sky scenes were insufficient to estimate {', '.join(missing_names)} reliably."
            )
        seasonal_prose = " ".join(s_parts)
    else:
        seasonal_prose = (
            "Seasonal stratification data were not available for the selected year; thermal "
            "evaluation reflects the multi-year composite window."
        )

    # --- Morphology & Land Cover Prose ---
    valid_zones = [
        (name, z) for name, z in zone_stats.items() if isinstance(z, dict) and z.get("lst") is not None
    ]
    built_pct = float(land_cover.get("Built-up") or 0.0)
    veg_pct = float(land_cover.get("Vegetation") or 0.0)
    water_pct = float(land_cover.get("Water") or 0.0)
    morph_parts: list[str] = []
    if built_pct > 0 or veg_pct > 0:
        morph_parts.append(
            f"ESA WorldCover 10 m classification shows {built_pct:.1f}% built-up cover "
            f"({built_area:.1f} km²), {veg_pct:.1f}% vegetation, and {water_pct:.1f}% open water "
            f"inside the {city_area:.1f} km² study boundary."
        )
    if valid_zones:
        hot_z_name, hot_z = max(valid_zones, key=lambda item: float(item[1]["lst"]))
        cool_z_name, cool_z = min(valid_zones, key=lambda item: float(item[1]["lst"]))
        z_spread = float(hot_z["lst"]) - float(cool_z["lst"])
        morph_parts.append(
            f"Across structural urban zones, {hot_z_name} surfaces averaged {float(hot_z['lst']):.2f}°C "
            f"(NDVI {float(hot_z.get('ndvi') or 0.0):.2f}), sitting {z_spread:.2f}°C warmer than "
            f"{cool_z_name} ({float(cool_z['lst']):.2f}°C)."
        )
    if mean_height > 0 or pop_density > 0:
        morph_parts.append(
            f"Built fabric averages {mean_height:.1f} m in height with a mean density of "
            f"{pop_density:,.0f} residents/km², shaping street-canyon heat trapping and evening cooling rates."
        )
    morphology_prose = " ".join(morph_parts)

    # --- OLS Vegetation Regression Prose ---
    r_val = float(regression.get("pearson_r") or 0.0)
    r2_val = float(regression.get("r_squared") or 0.0)
    slope_01 = float(regression.get("slope_per_0_1_ndvi") or 0.0)
    reg_p = float(regression.get("p_value") if regression.get("p_value") is not None else 1.0)
    reg_n = int(regression.get("sample_count") or 0)

    if reg_n >= 3:
        p_txt = "p < 0.001" if reg_p < 0.001 else f"p = {reg_p:.3f}"
        if r_val <= -0.55 and reg_p < 0.05:
            reg_lead = (
                f"Across {reg_n} sampled 30 m pixels, vegetation density strongly tracks surface cooling "
                f"(Pearson r = {r_val:.3f}, R² = {r2_val:.3f}, {p_txt}): each +0.10 gain in NDVI "
                f"aligns with {abs(slope_01):.2f}°C lower Land Surface Temperature."
            )
            reg_impl = (
                "Vegetation expansion in low-canopy districts is directly supported by the city's "
                "empirical surface temperature gradient."
            )
        elif r_val <= -0.25 and reg_p < 0.05:
            reg_lead = (
                f"Across {reg_n} sampled pixels, vegetation shows a moderate inverse relationship with "
                f"surface temperature (r = {r_val:.3f}, R² = {r2_val:.3f}, {p_txt}), corresponding to "
                f"{abs(slope_01):.2f}°C lower LST per +0.10 NDVI."
            )
            reg_impl = (
                "Because vegetation explains a partial share of variance, tree planting works best "
                "when paired with high-albedo roofs and cooler paving materials."
            )
        elif r_val < 0:
            reg_lead = (
                f"The {reg_n}-pixel sample shows a weak negative link between NDVI and LST "
                f"(r = {r_val:.3f}, R² = {r2_val:.3f}, {p_txt}, slope {slope_01:+.2f}°C per +0.10 NDVI)."
            )
            reg_impl = (
                "Coastal moisture, open water pixels, or dry bare soil likely dilute the linear "
                "vegetation signal, making roof reflectivity and shading equally important levers."
            )
        else:
            reg_lead = (
                f"In the {reg_n}-pixel sample, NDVI does not correlate negatively with LST "
                f"(r = {r_val:.3f}, R² = {r2_val:.3f}, {p_txt})."
            )
            reg_impl = (
                "Cool open water bodies (negative NDVI) or arid terrain dynamics offset the standard "
                "greenness slope, so site-specific shade and high-SRI surfaces should take precedence "
                "over broad turf irrigation."
            )
        regression_prose = f"{reg_lead} {reg_impl}"
    else:
        regression_prose = (
            "Too few valid pixels were returned to fit a statistically defensible NDVI-LST regression."
        )

    # --- Hotspot Section Intro ---
    if hotspots:
        top_h = hotspots[0]
        zones_tally: dict[str, int] = {}
        for h in hotspots:
            z = str(h.get("zone") or "Mixed")
            zones_tally[z] = zones_tally.get(z, 0) + 1
        dominant_zone = max(zones_tally, key=lambda k: zones_tally[k])
        hotspot_intro_prose = (
            f"Spatial non-maximum suppression isolated {len(hotspots)} distinct extreme-heat "
            f"neighborhoods across {short_city}, led by {strip_emojis(top_h.get('location') or top_h.get('zone') or 'Rank #1')} "
            f"at {float(top_h['lst']):.1f}°C ({float(top_h['lst_anomaly']):+.1f}°C above rural baseline; "
            f"Heat-Equity score {float(top_h['heat_risk_score']):.1f}/100). "
            f"{dominant_zone} districts account for the largest share ({zones_tally[dominant_zone]} of "
            f"{len(hotspots)}) of priority locations, combining low canopy cover with high solar absorption."
        )
    else:
        hotspot_intro_prose = (
            f"No isolated extreme-heat clusters above the 90th-percentile threshold were flagged "
            f"within {short_city}'s study boundary."
        )

    # --- Mitigation & Scenario Prose ---
    strategies = (analysis.get("mitigation") or {}).get("strategies") or []
    top_strats = [strip_emojis(s.get("title") or "") for s in strategies[:2] if s.get("title")]
    rh = float(weather.get("relative_humidity_pct") or 55.0)
    mit_parts = []
    if top_strats:
        mit_parts.append(
            f"Given {short_city}'s mean NDVI ({avg_ndvi:.2f}), surface albedo ({avg_albedo:.2f}), "
            f"and {exposed_pct:.1f}% extreme-heat population exposure, the highest-priority "
            f"interventions are {' and '.join(top_strats)}."
        )
    mit_parts.append(
        f"Scenario projections below apply an exponential diminishing-returns surface energy model "
        f"(EPA / Santamouris parameterization) calibrated to {built_area:.1f} km² of built-up area, "
        f"current canopy deficit, and {rh:.0f}% ambient relative humidity, with 2 m air temperature "
        f"attenuation set to 0.42 times surface LST reduction and urban forest carbon uptake at "
        f"9.2 t CO2 per hectare per year."
    )
    if custom_simulation and (
        float(custom_simulation.get("inputs", {}).get("green_pct", 0)) > 0
        or float(custom_simulation.get("inputs", {}).get("roof_pct", 0)) > 0
        or float(custom_simulation.get("inputs", {}).get("water_pct", 0)) > 0
    ):
        inp = custom_simulation["inputs"]
        mit_parts.append(
            f"The selected dashboard simulation ({inp['green_pct']:.0f}% canopy, {inp['roof_pct']:.0f}% "
            f"cool roofs, {inp['water_pct']:.0f}% permeable/blue surfaces) projects a "
            f"{float(custom_simulation['lst_drop']):.2f}°C surface drop "
            f"({float(custom_simulation['air_temp_drop']):.2f}°C at 2 m air height), bringing UHI "
            f"intensity to {float(custom_simulation['new_uhi']):.2f}°C and cutting peak cooling energy "
            f"demand by an estimated {float(custom_simulation['cooling_energy_savings_pct']):.1f}%."
        )
    mitigation_prose = " ".join(mit_parts)

    # --- Methodology & Uncertainty ---
    methodology_notes = [
        (
            "Thermal Infrared Physics",
            f"Landsat 8 and 9 Collection 2 Level-2 ST_B10 skin temperature (30 m, ASTER-GED "
            f"emissivity corrected), filtered via QA_PIXEL bits 0-5 and QA_RADSAT to exclude fill, "
            f"cloud, cirrus, shadow, snow, and saturated pixels. Mean radiometric uncertainty (ST_QA): ±{st_qa:.2f}°C.",
        ),
        (
            "Optical Indices & Albedo",
            "Surface reflectance bands SR_B2 through SR_B7 supply NDVI, NDBI, MNDWI, and Liang (2001) "
            "shortwave broadband albedo calibrated to OLI bandpasses.",
        ),
        (
            "Rural Baseline & Diurnal Layer",
            f"{strip_emojis(prov.get('rural_reference_method') or 'Elevation-matched (±150 m) non-urban 10 km buffer')}. "
            "Nighttime thermal retention derives from QC-filtered MODIS Terra and Aqua 8-day composites "
            "(MOD11A2 / MYD11A2, 1 km resolution).",
        ),
        (
            "Exposure & Ambient Stress",
            "Population counts and built-up height come from JRC GHSL P2023A (100 m), paired with "
            "Open-Meteo 2 m air temperature, relative humidity, and NOAA Rothfusz Heat Index.",
        ),
        (
            "Interpretation Limits",
            "Satellite LST measures radiant skin temperature of roofs, roads, and canopies under "
            "clear skies around late-morning overpass times; it is typically warmer than shaded 2 m "
            "meteorological air temperature and excludes overcast days.",
        ),
    ]

    data_mode_disclosure = None
    if not is_live:
        data_mode_disclosure = (
            "Data Provenance Notice: This assessment was generated in Scientific Fallback Demo Mode "
            "because live Google Earth Engine credentials were inactive. Values reflect a deterministic "
            "latitude and climate urban-energy model rather than direct satellite retrieval; authorize "
            "GEE_PROJECT in backend/.env to generate live multi-sensor reports."
        )

    # Clean advisory items for safe, human report presentation
    cleaned_advisory: Optional[dict[str, Any]] = None
    if advisory:
        cleaned_hotspots = []
        for item in (advisory.get("hotspot_advisories") or [])[:5]:
            cleaned_hotspots.append(
                {
                    "location": strip_emojis(item.get("location") or item.get("zone") or "Hotspot"),
                    "latitude": item.get("latitude"),
                    "longitude": item.get("longitude"),
                    "zone": strip_emojis(item.get("zone") or "Mixed"),
                    "temperature": strip_emojis(item.get("temperature") or ""),
                    "risk": str(item.get("risk") or "MODERATE").upper(),
                    "reason": clean_advisory_prose(item.get("reason")),
                    "immediate_actions": [clean_advisory_prose(x) for x in (item.get("immediate_actions") or []) if x],
                    "infrastructure": [clean_advisory_prose(x) for x in (item.get("infrastructure") or []) if x],
                    "policy": [clean_advisory_prose(x) for x in (item.get("policy") or []) if x],
                }
            )
        cleaned_advisory = {
            "summary": adv_summary,
            "hotspot_advisories": cleaned_hotspots,
            "general_recommendations": [
                clean_advisory_prose(r) for r in (advisory.get("general_recommendations") or []) if r
            ],
        }

    return {
        "full_city": full_city,
        "short_city": short_city,
        "severity_badge": severity_badge,
        "is_live": is_live,
        "data_mode_disclosure": data_mode_disclosure,
        "executive_paragraphs": [exec_p1, exec_p2],
        "thermal_evolution_prose": thermal_evolution_prose,
        "seasonal_prose": seasonal_prose,
        "morphology_prose": morphology_prose,
        "regression_prose": regression_prose,
        "hotspot_intro_prose": hotspot_intro_prose,
        "mitigation_prose": mitigation_prose,
        "methodology_notes": methodology_notes,
        "cleaned_advisory": cleaned_advisory,
    }
