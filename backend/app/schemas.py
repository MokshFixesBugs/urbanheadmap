"""Strict Pydantic v2 schemas for all UHI Detector API requests and responses."""
from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class CityInfo(BaseModel):
    city: str
    display_name: str
    lat: float
    lng: float
    bbox: list[float] = Field(min_length=4, max_length=4)
    city_area_km2: float
    country_code: Optional[str] = None


class GeocodeSuggestion(BaseModel):
    name: str
    display_name: str
    lat: float
    lng: float
    country: Optional[str] = None
    type: Optional[str] = None


class GeocodeResponse(BaseModel):
    query: str
    results: list[GeocodeSuggestion]


class DataProvenance(BaseModel):
    data_mode: Literal["live_gee", "fallback_demo"]
    provider_label: str
    warning: Optional[str] = None
    sensors: list[str]
    scene_count: int
    landsat8_count: int
    landsat9_count: int
    date_start: str
    date_end: str
    lst_uncertainty_c: float
    elevation_band_m: float = 150.0
    rural_reference_method: str
    city_area_km2: float
    built_up_area_km2: float
    max_cloud_cover: Optional[int] = 35
    generated_at: str


class DiurnalStats(BaseModel):
    day_urban_lst: float
    day_rural_lst: float
    day_uhi_intensity: float
    night_urban_lst: Optional[float] = None
    night_rural_lst: Optional[float] = None
    night_uhi_intensity: Optional[float] = None
    modis_day_uhi: Optional[float] = None
    oasis_effect: bool = False


class ForecastDay(BaseModel):
    date: str
    temp_max_c: float
    temp_min_c: float
    apparent_max_c: float


class WeatherSnapshot(BaseModel):
    available: bool
    source: str = "Open-Meteo"
    air_temp_c: Optional[float] = None
    apparent_temp_c: Optional[float] = None
    heat_index_c: Optional[float] = None
    relative_humidity_pct: Optional[float] = None
    wind_speed_kmh: Optional[float] = None
    heat_stress_level: str = "Unknown"
    surface_minus_air_c: Optional[float] = None
    timezone: Optional[str] = None
    forecast_7d: list[ForecastDay] = Field(default_factory=list)


class PopulationExposure(BaseModel):
    total_population: int
    exposed_extreme_pop: int
    exposed_pct: float
    mean_pop_density_km2: float
    mean_building_height_m: float


class ZoneStat(BaseModel):
    lst: float
    median_lst: Optional[float] = None
    ndvi: float
    albedo: Optional[float] = None
    area_pct: Optional[float] = None


class Hotspot(BaseModel):
    lat: float
    lng: float
    lst: float
    lst_anomaly: float
    severity_tier: int = Field(ge=1, le=5)
    severity_label: str
    ndvi: Optional[float] = None
    ndbi: Optional[float] = None
    albedo: Optional[float] = None
    zone: str
    location: str
    pop_density: float = 0.0
    heat_risk_score: float = Field(ge=0.0, le=100.0)
    reason: str


class ScatterPoint(BaseModel):
    ndvi: float
    lst: float


class ScatterRegression(BaseModel):
    pearson_r: float
    r_squared: float
    slope: Optional[float] = None
    slope_per_0_1_ndvi: float
    intercept: float
    p_value: float
    sample_count: int
    interpretation: str


class TileUrls(BaseModel):
    lst_tile_url: Optional[str] = None
    severity_tile_url: Optional[str] = None
    ndvi_tile_url: Optional[str] = None
    albedo_tile_url: Optional[str] = None
    night_lst_tile_url: Optional[str] = None
    vulnerability_tile_url: Optional[str] = None
    before_tile_url: Optional[str] = None
    after_tile_url: Optional[str] = None


class TileVisMetadata(BaseModel):
    lst_min: float
    lst_max: float
    lst_palette: list[str]
    severity_labels: list[str]
    severity_palette: list[str]
    ndvi_min: float = -0.2
    ndvi_max: float = 0.8
    albedo_min: float = 0.05
    albedo_max: float = 0.45
    night_min: Optional[float] = None
    night_max: Optional[float] = None
    before_period: str = "2015–2017"
    after_period: str = "2023–2025"
    baseline_lst: float
    current_lst: float
    decade_delta_c: float


class MitigationStrategy(BaseModel):
    id: str
    title: str
    description: str
    lst_reduction: str
    air_reduction: str
    difficulty: str
    timeframe: str
    icon: str
    type: str
    relevance_reason: str


class MitigationPlan(BaseModel):
    severity: str
    intensity: float
    oasis_effect: bool = False
    strategies: list[MitigationStrategy]


class AnalysisResponse(BaseModel):
    # Legacy backwards-compatible keys
    city: str
    lat: float
    lng: float
    bbox: list[float]
    uhi_intensity: float
    urban_lst: float
    rural_lst: float
    peak_lst: float
    avg_ndvi: float
    hotspot_count: int
    zone_stats: dict[str, ZoneStat]
    land_cover: dict[str, float]
    hotspots: list[Hotspot]
    scatter: list[ScatterPoint]
    tile_urls: TileUrls
    mitigation: MitigationPlan

    # New scientific & production fields
    city_slug: str
    avg_albedo: float
    p90_lst: float
    diurnal: DiurnalStats
    population_exposure: PopulationExposure
    weather: WeatherSnapshot
    regression: ScatterRegression
    tile_vis: TileVisMetadata
    provenance: DataProvenance


class TrendPoint(BaseModel):
    year: int
    urban: Optional[float] = None
    suburban: Optional[float] = None
    green: Optional[float] = None
    suhi: Optional[float] = None
    scene_count: Optional[int] = None


class TrendResponse(BaseModel):
    city: str
    trend: list[TrendPoint]
    warming_rate_per_decade_c: Optional[float] = None
    p_value: Optional[float] = None
    season_window: str
    provenance_mode: Literal["live_gee", "fallback_demo"]


class SeasonPoint(BaseModel):
    season: str
    lst: Optional[float] = None
    rural_lst: Optional[float] = None
    uhi_intensity: Optional[float] = None
    ndvi: Optional[float] = None
    scene_count: Optional[int] = None
    start: str
    end: str


class SeasonalResponse(BaseModel):
    city: str
    year: int
    climate_regime: str
    seasons: list[SeasonPoint]
    provenance_mode: Literal["live_gee", "fallback_demo"]


class CompareResponse(BaseModel):
    city1: AnalysisResponse
    city2: AnalysisResponse


class InspectResponse(BaseModel):
    lat: float
    lng: float
    location: str
    lst: float
    lst_anomaly: float
    severity_tier: int
    severity_label: str
    ndvi: Optional[float] = None
    ndbi: Optional[float] = None
    mndwi: Optional[float] = None
    albedo: Optional[float] = None
    emissivity: Optional[float] = None
    land_cover_class: str
    zone: str
    elevation_m: Optional[float] = None
    building_height_m: Optional[float] = None
    pop_density_km2: Optional[float] = None
    data_mode: Literal["live_gee", "fallback_demo"]
    explanation: str


class SimulationInputs(BaseModel):
    green_pct: float
    roof_pct: float
    water_pct: float


class SimulationResponse(BaseModel):
    # Legacy keys
    lst_drop: float
    new_uhi: float
    carbon_offset: float
    inputs: SimulationInputs
    city: str
    # Calibrated physics keys
    air_temp_drop: float
    cooling_energy_savings_pct: float
    added_green_area_ha: float
    built_up_area_km2: float
    humidity_factor: float
    methodology_note: str


class HotspotAdvisory(BaseModel):
    location: str
    latitude: float
    longitude: float
    zone: str
    temperature: str
    risk: Literal["LOW", "MODERATE", "HIGH", "CRITICAL"]
    reason: str
    immediate_actions: list[str]
    infrastructure: list[str]
    policy: list[str]


class SuggestionsPayload(BaseModel):
    summary: str
    hotspot_advisories: list[HotspotAdvisory]
    general_recommendations: list[str]


class SuggestRequest(BaseModel):
    city: str = Field(..., min_length=1, max_length=160)
    data: Optional[dict[str, Any]] = None
    force_refresh: bool = False

    @field_validator("city")
    @classmethod
    def strip_non_empty_city(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("city must not be empty")
        return clean


class SuggestionsResponse(BaseModel):
    city: str
    source: Literal["gemini_ai", "rule_based_fallback"]
    model: Optional[str] = None
    key_slot: Optional[Literal["primary", "fallback"]] = None
    suggestions: SuggestionsPayload


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    data_mode: Literal["live_gee", "fallback_demo"]
    configured_mode: str
    gee_configured: bool
    gee_ready: bool
    gee_fallback_configured: bool = False
    gee_active_slot: Optional[Literal["primary", "fallback"]] = None
    gee_error: Optional[str] = None
    gemini_configured: bool
    gemini_fallback_configured: bool = False
    gemini_model: str
    cache: dict[str, Any]


class ProviderResourceLink(BaseModel):
    label: str
    url: str
    kind: Literal["console", "docs"]
    description: str


class ApiKeySlotStatus(BaseModel):
    id: str
    env_var: str
    service: str
    role: str
    label: str
    description: str
    required: bool
    secret: bool
    configured: bool
    masked_preview: Optional[str] = None
    value: Optional[str] = None
    source: Literal["env_file", "environment", "browser", "unset"]
    used_by: list[str]
    docs_url: Optional[str] = None
    docs_label: Optional[str] = None
    guide_url: Optional[str] = None


class KeylessServiceInfo(BaseModel):
    id: str
    name: str
    provider: str
    purpose: str
    requires_key: Literal[False] = False
    docs_url: Optional[str] = None


class ServiceReadinessSummary(BaseModel):
    gemini_configured: bool
    gemini_primary_configured: bool
    gemini_fallback_configured: bool
    gemini_active_slot: Optional[Literal["primary", "fallback"]] = None
    gemini_model: str
    gemini_fallback_model: str
    gee_configured: bool
    gee_primary_configured: bool
    gee_fallback_configured: bool
    gee_ready: bool
    gee_data_mode: Literal["live_gee", "fallback_demo"]
    gee_active_slot: Optional[Literal["primary", "fallback"]] = None
    gee_error: Optional[str] = None


class ApiKeysStatusResponse(BaseModel):
    writable: bool
    write_block_reason: Optional[str] = None
    requires_admin_token: bool
    env_file_present: bool
    browser_keys_enabled: bool = False
    recommended_gemini_models: list[str]
    keys: list[ApiKeySlotStatus]
    keyless_services: list[KeylessServiceInfo]
    provider_links: dict[str, list[ProviderResourceLink]] = Field(default_factory=dict)
    summary: ServiceReadinessSummary


class UpdateApiKeysRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gemini_api_key: Optional[str] = None
    gemini_fallback_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    gemini_fallback_model: Optional[str] = None
    gee_project: Optional[str] = None
    gee_fallback_project: Optional[str] = None


class UpdateApiKeysResponse(BaseModel):
    updated_keys: list[str]
    persisted_to_env: bool
    message: str
    status: ApiKeysStatusResponse


class KeyVerifySlotResult(BaseModel):
    id: str
    env_var: str
    status: Literal["valid", "invalid", "unconfigured"]
    message: str


class VerifyApiKeysResponse(BaseModel):
    results: list[KeyVerifySlotResult]
    summary: ServiceReadinessSummary
