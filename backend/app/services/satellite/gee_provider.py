"""Production Google Earth Engine provider (Landsat 8+9 C2 L2, WorldCover, MODIS, GHSL, DEM)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import logging
import threading
from typing import Optional

import ee
from google.oauth2 import credentials as oauth_credentials
from google.oauth2 import service_account

from app.services.analytics import (
    LIANG_OLI_BANDS,
    LIANG_OLI_OFFSET,
    LST_PALETTE,
    SEVERITY_LABELS,
    SEVERITY_PALETTE,
    classify_severity_tier,
    compute_heat_risk_score,
    compute_linear_warming_trend,
    compute_ndvi_lst_regression,
    deduplicate_hotspots_nms,
    default_trend_years,
    explain_hotspot,
    get_climate_seasons,
    get_peak_summer_window,
    next_day_iso,
    normalize_land_cover,
)
from app.services.geocoding import reverse_geocode, slugify_city

logger = logging.getLogger("uhi.gee")

_gee_lock = threading.RLock()
_gee_session_lock = threading.RLock()
_initialized_project: Optional[str] = None
_initialized_cred_hash: str = ""

_WORLDCOVER_NAMES = {
    10: "Tree cover",
    20: "Shrubland",
    30: "Grassland",
    40: "Cropland",
    50: "Built-up",
    60: "Bare / sparse vegetation",
    70: "Snow and ice",
    80: "Permanent water bodies",
    90: "Herbaceous wetland",
    95: "Mangroves",
    100: "Moss and lichen",
}

_ZONE_ID_TO_NAME = {
    1: "CBD",
    2: "Industrial",
    3: "Residential",
    4: "Suburban",
    5: "Parks",
    6: "Water",
}


def reset_initialized_gee_project() -> None:
    """Clear cached Earth Engine initialized project so runtime key updates take effect."""
    global _initialized_project, _initialized_cred_hash
    with _gee_lock:
        _initialized_project = None
        _initialized_cred_hash = ""


def build_gee_credentials(credentials_json: str, project_id: str = ""):
    """Build Google OAuth2 or Service Account credentials from JSON text for Earth Engine."""
    clean_json = (credentials_json or "").strip()
    if not clean_json:
        raise ValueError("Empty GEE credentials JSON.")

    info = json.loads(clean_json)
    if not isinstance(info, dict):
        raise ValueError("GEE credentials JSON must be a JSON object.")

    if info.get("type") == "service_account":
        return service_account.Credentials.from_service_account_info(
            info,
            scopes=ee.oauth.SCOPES,
        )

    refresh_token = info.get("refresh_token")
    if refresh_token:
        quota_project = (
            info.get("project")
            or info.get("quota_project_id")
            or (project_id or "").strip()
            or None
        )
        return oauth_credentials.Credentials(
            None,
            refresh_token=refresh_token,
            token_uri=ee.oauth.TOKEN_URI,
            client_id=info.get("client_id") or ee.oauth.CLIENT_ID,
            client_secret=info.get("client_secret") or ee.oauth.CLIENT_SECRET,
            scopes=info.get("scopes") or ee.oauth.SCOPES,
            quota_project_id=quota_project,
        )

    raise ValueError(
        "Unsupported GEE credentials JSON: expected a GCP Service Account JSON or Earth Engine OAuth JSON."
    )


def initialize_gee(project_id: str, credentials_json: str = "") -> None:
    """Thread-safe Earth Engine initialization against a configured Cloud Project."""
    global _initialized_project, _initialized_cred_hash
    clean_proj = (project_id or "").strip()
    clean_creds = (credentials_json or "").strip()
    if not clean_proj:
        raise RuntimeError("GEE_PROJECT is not configured in backend/.env.")

    cred_hash = (
        hashlib.sha256(clean_creds.encode("utf-8")).hexdigest()[:16]
        if clean_creds
        else ""
    )

    with _gee_lock:
        if _initialized_project == clean_proj and _initialized_cred_hash == cred_hash:
            return
        try:
            if clean_creds:
                creds = build_gee_credentials(clean_creds, clean_proj)
                ee.Initialize(credentials=creds, project=clean_proj)
            else:
                ee.Initialize(project=clean_proj)
            _initialized_project = clean_proj
            _initialized_cred_hash = cred_hash
        except Exception as exc:
            _initialized_project = None
            _initialized_cred_hash = ""
            raise RuntimeError(f"GEE initialization failed for project '{clean_proj}': {exc}") from exc


def _bbox_to_geometry(bbox: list[float]) -> ee.Geometry:
    south, west, north, east = bbox
    return ee.Geometry.Rectangle([west, south, east, north])


def _preprocess_landsat_c2_l2(image: ee.Image) -> ee.Image:
    """Apply USGS Collection 2 Level-2 QA masks, ST_B10/ST_QA/ST_EMIS, and Liang (2001) OLI albedo."""
    qa = image.select("QA_PIXEL")
    radsat = image.select("QA_RADSAT")

    # Bits 0=Fill, 1=Dilated Cloud, 2=Cirrus, 3=Cloud, 4=Cloud Shadow, 5=Snow
    clear_mask = (
        qa.bitwiseAnd(1 << 0).eq(0)
        .And(qa.bitwiseAnd(1 << 1).eq(0))
        .And(qa.bitwiseAnd(1 << 2).eq(0))
        .And(qa.bitwiseAnd(1 << 3).eq(0))
        .And(qa.bitwiseAnd(1 << 4).eq(0))
        .And(qa.bitwiseAnd(1 << 5).eq(0))
        .And(radsat.eq(0))
    )

    # Surface Reflectance scaling: DN * 0.0000275 - 0.2
    sr_bands = ["SR_B2", "SR_B3", "SR_B4", "SR_B5", "SR_B6", "SR_B7"]
    sr = image.select(sr_bands).multiply(0.0000275).add(-0.2).clamp(0.0, 1.0)

    # Native USGS C2 L2 Surface Temperature (already ASTER-GED emissivity corrected)
    lst = (
        image.select("ST_B10")
        .multiply(0.00341802)
        .add(149.0)
        .subtract(273.15)
        .rename("LST")
    )
    valid_lst = lst.gte(-40.0).And(lst.lte(75.0))

    st_qa = image.select("ST_QA").multiply(0.01).rename("ST_QA_C")
    emis = image.select("ST_EMIS").multiply(0.0001).rename("EMIS")

    ndvi = sr.normalizedDifference(["SR_B5", "SR_B4"]).rename("NDVI")
    ndbi = sr.normalizedDifference(["SR_B6", "SR_B5"]).rename("NDBI")
    mndwi = sr.normalizedDifference(["SR_B3", "SR_B6"]).rename("MNDWI")

    # Liang (2001) shortwave broadband albedo mapped to Landsat 8/9 OLI bands (B2, B4, B5, B6, B7)
    albedo_acc = ee.Image.constant(LIANG_OLI_OFFSET)
    for band_name, coeff in LIANG_OLI_BANDS:
        albedo_acc = albedo_acc.add(sr.select(band_name).multiply(coeff))
    albedo = albedo_acc.clamp(0.0, 1.0).rename("ALBEDO")

    return (
        image.addBands([lst, st_qa, emis, ndvi, ndbi, mndwi, albedo])
        .updateMask(clear_mask.And(valid_lst))
        .select(["LST", "ST_QA_C", "EMIS", "NDVI", "NDBI", "MNDWI", "ALBEDO"])
    )


def _merged_landsat_collection(
    geometry: ee.Geometry,
    start_date,
    end_date,
    max_cloud_cover: int = 35,
    max_scenes_per_sensor: Optional[int] = 30,
) -> tuple[ee.ImageCollection, ee.ImageCollection, ee.ImageCollection]:
    l8 = (
        ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
        .filterBounds(geometry)
        .filterDate(start_date, end_date)
        .filter(ee.Filter.lt("CLOUD_COVER", max_cloud_cover))
    )
    l9 = (
        ee.ImageCollection("LANDSAT/LC09/C02/T1_L2")
        .filterBounds(geometry)
        .filterDate(start_date, end_date)
        .filter(ee.Filter.lt("CLOUD_COVER", max_cloud_cover))
    )
    if max_scenes_per_sensor is not None:
        l8 = l8.sort("system:time_start", False).limit(max_scenes_per_sensor)
        l9 = l9.sort("system:time_start", False).limit(max_scenes_per_sensor)
    l8 = l8.map(_preprocess_landsat_c2_l2)
    l9 = l9.map(_preprocess_landsat_c2_l2)
    return l8.merge(l9), l8, l9


def _get_dem(lat: float) -> ee.Image:
    if -55.0 <= lat <= 59.0:
        return ee.Image("USGS/SRTMGL1_003").select("elevation").rename("ELEV")
    return ee.ImageCollection("COPERNICUS/DEM/GLO30").select("DEM").mosaic().rename("ELEV")


def _build_zone_band(
    worldcover: ee.Image,
    built_height: ee.Image,
    ndvi: ee.Image,
    ndbi: ee.Image,
    mndwi: ee.Image,
) -> ee.Image:
    """Mutually exclusive integer structural zone band (1..6)."""
    is_water = worldcover.eq(80).Or(mndwi.gt(0.2))
    is_park = is_water.Not().And(worldcover.eq(10).Or(ndvi.gt(0.38)))
    is_cbd = (
        is_water.Not()
        .And(is_park.Not())
        .And(worldcover.eq(50))
        .And(built_height.gte(15.0).Or(ndbi.gt(0.12).And(ndvi.lt(0.12))))
    )
    is_ind = (
        is_water.Not()
        .And(is_park.Not())
        .And(is_cbd.Not())
        .And(worldcover.eq(50))
        .And(built_height.lt(15.0))
        .And(ndbi.gt(0.05))
        .And(ndvi.lt(0.18))
    )
    is_res = (
        is_water.Not()
        .And(is_park.Not())
        .And(is_cbd.Not())
        .And(is_ind.Not())
        .And(worldcover.eq(50))
    )

    zone = ee.Image(4)  # Default: Suburban / Peri-urban
    zone = zone.where(is_res, 3)
    zone = zone.where(is_ind, 2)
    zone = zone.where(is_cbd, 1)
    zone = zone.where(is_park, 5)
    zone = zone.where(is_water, 6)
    return zone.rename("ZONE").toInt()


def _modis_diurnal_collection(geometry: ee.Geometry, start_date, end_date) -> ee.Image:
    """QC-masked MODIS Terra+Aqua Day & Night 8-day LST composite."""
    def _prep_modis(img: ee.Image) -> ee.Image:
        qc_day = img.select("QC_Day").bitwiseAnd(3).eq(0)
        qc_night = img.select("QC_Night").bitwiseAnd(3).eq(0)
        day_c = img.select("LST_Day_1km").multiply(0.02).subtract(273.15).updateMask(qc_day).rename("MODIS_DAY")
        night_c = img.select("LST_Night_1km").multiply(0.02).subtract(273.15).updateMask(qc_night).rename("MODIS_NIGHT")
        return day_c.addBands(night_c)

    terra = ee.ImageCollection("MODIS/061/MOD11A2").filterBounds(geometry).filterDate(start_date, end_date).map(_prep_modis)
    aqua = ee.ImageCollection("MODIS/061/MYD11A2").filterBounds(geometry).filterDate(start_date, end_date).map(_prep_modis)
    return terra.merge(aqua).median()


def _build_vuln_image(lst: ee.Image, rural_lst: float, ghsl_pop: ee.Image, ndvi: ee.Image) -> ee.Image:
    """Build Heat-Equity vulnerability raster aligned with compute_heat_risk_score (0.50 / 0.30 / 0.20)."""
    anom_img = lst.subtract(rural_lst)
    return (
        anom_img.add(1.0).divide(8.0).clamp(0.0, 1.0).multiply(0.50)
        .add(ghsl_pop.multiply(100.0).add(1.0).log().divide(10.2).clamp(0.0, 1.0).multiply(0.30))
        .add(ee.Image(0.6).subtract(ndvi).divide(0.7).clamp(0.0, 1.0).multiply(0.20))
        .multiply(100.0)
    )


def _safe_map_url(key: str, ee_image: ee.Image, vis_params: dict) -> Optional[str]:
    """Mint one Earth Engine tile URL safely, logging and returning None on failure."""
    try:
        return ee_image.getMapId(vis_params)["tile_fetcher"].url_format
    except Exception as exc:
        logger.warning("GEE getMapId failed for layer '%s': %s", key, exc)
        return None


class LiveGEEProvider:
    """Google Earth Engine live satellite provider."""

    mode = "live_gee"

    def __init__(self, project_id: str, credentials_json: str = ""):
        self.project_id = project_id
        self.credentials_json = (credentials_json or "").strip()
        self._init_ee()

    def _init_ee(self) -> None:
        if self.credentials_json:
            initialize_gee(self.project_id, self.credentials_json)
        else:
            initialize_gee(self.project_id)

    def mint_tile_urls(
        self,
        city_info: dict,
        lst_min: float,
        lst_max: float,
        rural_lst: float,
        date_start: str,
        date_end: str,
        max_cloud_cover: int = 35,
    ) -> dict[str, Optional[str]]:
        """Concurrently mint fresh Earth Engine getMapId tile URLs for all thermal & spectral layers."""
        with _gee_session_lock:
            return self._mint_tile_urls_locked(
                city_info,
                lst_min,
                lst_max,
                rural_lst,
                date_start,
                date_end,
                max_cloud_cover=max_cloud_cover,
            )

    def _mint_tile_urls_locked(
        self,
        city_info: dict,
        lst_min: float,
        lst_max: float,
        rural_lst: float,
        date_start: str,
        date_end: str,
        max_cloud_cover: int = 35,
    ) -> dict[str, Optional[str]]:
        self._init_ee()
        geometry = _bbox_to_geometry(city_info["bbox"])
        rural_ring = geometry.buffer(10_000)
        end_excl = next_day_iso(date_end)

        img = _merged_landsat_collection(
            rural_ring, date_start, end_excl, max_cloud_cover=max_cloud_cover
        )[0].median()
        lst = img.select("LST")
        ndvi = img.select("NDVI")
        albedo = img.select("ALBEDO")
        modis = _modis_diurnal_collection(rural_ring, date_start, end_excl)
        ghsl_pop = ee.Image("JRC/GHSL/P2023A/GHS_POP/2020").select("population_count").unmask(0)

        baseline_col, _, _ = _merged_landsat_c2_compat(geometry, "2015-01-01", next_day_iso("2017-12-31"))
        baseline_img = ee.Image(
            ee.Algorithms.If(
                baseline_col.size().gt(0),
                baseline_col.median().select("LST"),
                ee.Image.constant(0).rename("LST").updateMask(0),
            )
        )

        anom_img = lst.subtract(rural_lst)
        severity_img = (
            ee.Image(1)
            .where(anom_img.gte(1.0), 2)
            .where(anom_img.gte(2.5), 3)
            .where(anom_img.gte(4.0), 4)
            .where(anom_img.gte(5.5), 5)
            .updateMask(anom_img.gte(0.0))
        )
        vuln_img = _build_vuln_image(lst, rural_lst, ghsl_pop, ndvi)

        shared_lst_vis = {"min": lst_min, "max": lst_max, "palette": LST_PALETTE}
        night_min = round(lst_min - 11.0, 1)
        night_max = round(lst_max - 11.0, 1)

        specs = {
            "lst_tile_url": (lst.clip(geometry), shared_lst_vis),
            "severity_tile_url": (severity_img.clip(geometry), {"min": 1, "max": 5, "palette": SEVERITY_PALETTE}),
            "ndvi_tile_url": (ndvi.clip(geometry), {"min": -0.2, "max": 0.8, "palette": ["#ef4444", "#fde047", "#4ade80", "#15803d"]}),
            "albedo_tile_url": (albedo.clip(geometry), {"min": 0.05, "max": 0.45, "palette": ["#1e1b4b", "#4338ca", "#38bdf8", "#f8fafc"]}),
            "night_lst_tile_url": (
                modis.select("MODIS_NIGHT").clip(geometry),
                {"min": night_min, "max": night_max, "palette": ["#0f172a", "#1d4ed8", "#f97316", "#ef4444"]},
            ),
            "vulnerability_tile_url": (
                vuln_img.clip(geometry),
                {"min": 10, "max": 90, "palette": ["#0284c7", "#facc15", "#f97316", "#b91c1c"]},
            ),
            "before_tile_url": (baseline_img.clip(geometry), shared_lst_vis),
        }

        urls: dict[str, Optional[str]] = {}
        with ThreadPoolExecutor(max_workers=7) as pool:
            futures = {
                key: pool.submit(_safe_map_url, key, ee_img, vis)
                for key, (ee_img, vis) in specs.items()
            }
            for key, fut in futures.items():
                urls[key] = fut.result()

        urls["after_tile_url"] = urls.get("lst_tile_url")
        return urls

    def analyze_city(self, city_info: dict) -> dict:
        with _gee_session_lock:
            return self._analyze_city_locked(city_info)

    def _analyze_city_locked(self, city_info: dict) -> dict:
        self._init_ee()
        bbox = city_info["bbox"]
        lat_c = float(city_info["lat"])
        lng_c = float(city_info["lng"])
        geometry = _bbox_to_geometry(bbox)
        rural_ring = geometry.buffer(10_000)
        outer_ring = rural_ring.difference(geometry)

        today_date = datetime.now(timezone.utc).date()
        now_year = today_date.year
        date_end = today_date.isoformat()
        end_excl = next_day_iso(date_end)
        date_start = f"{now_year - 2}-01-01"
        used_cloud_cover = 35

        worldcover = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map").rename("WC")
        dem = _get_dem(lat_c)
        urban_mask = worldcover.eq(50)
        urb_elev_expr = dem.updateMask(urban_mask).reduceRegion(
            reducer=ee.Reducer.median(),
            geometry=geometry,
            scale=250,
            maxPixels=1e8,
            bestEffort=True,
            tileScale=4,
        ).get("ELEV")

        merged, l8_col, l9_col = _merged_landsat_collection(
            rural_ring, date_start, end_excl, max_cloud_cover=used_cloud_cover
        )
        counts = ee.Dictionary(
            {
                "total": merged.size(),
                "l8": l8_col.size(),
                "l9": l9_col.size(),
                "urb_elev": urb_elev_expr,
            }
        ).getInfo()

        urb_elev_raw = counts.get("urb_elev")
        if (counts.get("total") or 0) < 3:
            date_start = f"{now_year - 3}-01-01"
            used_cloud_cover = 45
            merged, l8_col, l9_col = _merged_landsat_collection(
                rural_ring, date_start, end_excl, max_cloud_cover=used_cloud_cover
            )
            counts = ee.Dictionary(
                {"total": merged.size(), "l8": l8_col.size(), "l9": l9_col.size()}
            ).getInfo()

        if (counts.get("total") or 0) == 0:
            raise RuntimeError("No clear Landsat 8/9 Collection 2 scenes available for this location.")

        img = merged.median()
        built_height = ee.Image("JRC/GHSL/P2023A/GHS_BUILT_H/2018").select("built_height").unmask(0).rename("HEIGHT")
        ghsl_pop = ee.Image("JRC/GHSL/P2023A/GHS_POP/2020").select("population_count").unmask(0).rename("POP")

        # Elevation-controlled Yale SUE-inspired urban vs. outer rural buffer masks
        rural_land_mask = (
            worldcover.eq(10)
            .Or(worldcover.eq(20))
            .Or(worldcover.eq(30))
            .Or(worldcover.eq(40))
            .Or(worldcover.eq(60))
        )
        urb_elev_num = float(urb_elev_raw) if urb_elev_raw is not None else 50.0
        elev_ok = dem.subtract(urb_elev_num).abs().lte(150.0)
        rural_ref_mask = rural_land_mask.And(elev_ok)

        lst = img.select("LST")
        ndvi = img.select("NDVI")
        ndbi = img.select("NDBI")
        mndwi = img.select("MNDWI")
        zone_band = _build_zone_band(worldcover, built_height, ndvi, ndbi, mndwi)

        modis = _modis_diurnal_collection(rural_ring, date_start, end_excl)

        # Baseline 2015–2017 Landsat 8 median for Before/After comparison
        baseline_col, _, _ = _merged_landsat_c2_compat(geometry, "2015-01-01", next_day_iso("2017-12-31"))
        baseline_img = ee.Image(
            ee.Algorithms.If(
                baseline_col.size().gt(0),
                baseline_col.median().select("LST"),
                ee.Image.constant(0).rename("LST").updateMask(0),
            )
        )

        # Batch 1: Core scalars, percentiles, zones, WorldCover areas, MODIS diurnal, GHSL total pop
        # Split into 4 independent parallel reductions with tileScale to stay under GEE user memory limits.
        p_stats = lst.reduceRegion(
            reducer=ee.Reducer.percentile([2, 90, 98]).combine(ee.Reducer.max(), sharedInputs=True),
            geometry=geometry,
            scale=120,
            maxPixels=1e9,
            bestEffort=True,
            tileScale=4,
        )
        urban_lst_d = lst.updateMask(urban_mask).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geometry, scale=120, maxPixels=1e9, bestEffort=True, tileScale=4
        )
        rural_lst_d = lst.updateMask(rural_ref_mask).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=outer_ring, scale=180, maxPixels=1e9, bestEffort=True, tileScale=4
        )
        rural_lst_fb_d = lst.updateMask(rural_ref_mask).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=rural_ring, scale=180, maxPixels=1e9, bestEffort=True, tileScale=4
        )
        fallback_city_lst = lst.reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geometry, scale=120, maxPixels=1e9, bestEffort=True, tileScale=4
        )
        city_spectral = img.select(["NDVI", "ALBEDO", "ST_QA_C"]).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geometry, scale=120, maxPixels=1e9, bestEffort=True, tileScale=4
        )
        baseline_mean = baseline_img.updateMask(urban_mask).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geometry, scale=150, maxPixels=1e9, bestEffort=True, tileScale=4
        )

        zone_grouped = (
            img.select(["LST", "NDVI", "ALBEDO"])
            .addBands(zone_band)
            .reduceRegion(
                reducer=ee.Reducer.mean().repeat(3).group(groupField=3, groupName="zone"),
                geometry=geometry,
                scale=120,
                maxPixels=1e9,
                bestEffort=True,
                tileScale=4,
            )
        )

        wc_grouped = (
            ee.Image.pixelArea()
            .addBands(worldcover)
            .reduceRegion(
                reducer=ee.Reducer.sum().group(groupField=1, groupName="wc"),
                geometry=geometry,
                scale=100,
                maxPixels=1e9,
                bestEffort=True,
                tileScale=4,
            )
        )

        modis_urb = modis.updateMask(urban_mask).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geometry, scale=1000, maxPixels=1e8, bestEffort=True, tileScale=2
        )
        modis_rur = modis.updateMask(rural_ref_mask).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=outer_ring, scale=1000, maxPixels=1e8, bestEffort=True, tileScale=2
        )
        modis_rur_fb = modis.updateMask(rural_ref_mask).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=rural_ring, scale=1000, maxPixels=1e8, bestEffort=True, tileScale=2
        )

        pop_total_d = ghsl_pop.reduceRegion(
            reducer=ee.Reducer.sum(), geometry=geometry, scale=100, maxPixels=1e9, bestEffort=True, tileScale=4
        )
        pop_density_d = ghsl_pop.multiply(100.0).reduceRegion(  # 100m cell = 0.01 km2 -> *100 = /km2
            reducer=ee.Reducer.mean(), geometry=geometry, scale=100, maxPixels=1e9, bestEffort=True, tileScale=4
        )
        height_mean_d = built_height.updateMask(urban_mask).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geometry, scale=100, maxPixels=1e9, bestEffort=True, tileScale=4
        )

        group_a = ee.Dictionary(
            {
                "p_stats": p_stats,
                "urban_lst": urban_lst_d.get("LST"),
                "rural_lst": rural_lst_d.get("LST"),
                "rural_lst_fb": rural_lst_fb_d.get("LST"),
                "fallback_lst": fallback_city_lst.get("LST"),
                "spectral": city_spectral,
                "zone_grouped": zone_grouped,
            }
        )
        group_b = ee.Dictionary({"baseline_lst": baseline_mean.get("LST")})
        group_c = ee.Dictionary(
            {
                "modis_urb": modis_urb,
                "modis_rur": modis_rur,
                "modis_rur_fb": modis_rur_fb,
            }
        )
        group_d = ee.Dictionary(
            {
                "wc_grouped": wc_grouped,
                "pop_total": pop_total_d.get("POP"),
                "pop_density": pop_density_d.get("POP"),
                "mean_height": height_mean_d.get("HEIGHT"),
            }
        )

        batch1: dict = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(g.getInfo) for g in (group_a, group_b, group_c, group_d)]
            for fut in futs:
                batch1.update(fut.result() or {})

        city_mean_val = float(batch1["fallback_lst"]) if batch1.get("fallback_lst") is not None else 34.0
        urban_lst = float(batch1["urban_lst"]) if batch1.get("urban_lst") is not None else city_mean_val
        if batch1.get("rural_lst") is not None:
            rural_lst = float(batch1["rural_lst"])
        elif batch1.get("rural_lst_fb") is not None:
            rural_lst = float(batch1["rural_lst_fb"])
        else:
            rural_lst = city_mean_val - 2.0
        uhi_intensity = round(urban_lst - rural_lst, 2)

        p_dict = batch1.get("p_stats") or {}
        p2_lst = float(p_dict["LST_p2"]) if p_dict.get("LST_p2") is not None else (rural_lst - 4.0)
        p90_lst = float(p_dict["LST_p90"]) if p_dict.get("LST_p90") is not None else (urban_lst + 3.0)
        p98_lst = float(p_dict["LST_p98"]) if p_dict.get("LST_p98") is not None else (urban_lst + 6.0)
        peak_lst = float(p_dict["LST_max"]) if p_dict.get("LST_max") is not None else p98_lst

        spectral = batch1.get("spectral") or {}
        avg_ndvi = round(float(spectral["NDVI"]), 3) if spectral.get("NDVI") is not None else 0.22
        avg_albedo = round(float(spectral["ALBEDO"]), 3) if spectral.get("ALBEDO") is not None else 0.16
        st_qa_c = round(float(spectral["ST_QA_C"]), 2) if spectral.get("ST_QA_C") is not None else 1.4

        baseline_lst = float(batch1["baseline_lst"]) if batch1.get("baseline_lst") is not None else (urban_lst - 0.6)
        decade_delta_c = round(urban_lst - baseline_lst, 2)

        # Parse WorldCover area breakdown -> 100% normalized
        wc_groups = (batch1.get("wc_grouped") or {}).get("groups") or []
        raw_wc = {10: 0.0, 20: 0.0, 30: 0.0, 40: 0.0, 50: 0.0, 60: 0.0, 80: 0.0}
        other_area = 0.0
        for g in wc_groups:
            code = int(g["wc"]) if g.get("wc") is not None else -1
            area = float(g["sum"]) if g.get("sum") is not None else 0.0
            if code in raw_wc:
                raw_wc[code] += area
            else:
                other_area += area

        built_up_area_km2 = round((raw_wc[50] / 1e6), 2) if raw_wc[50] > 0 else round(city_info["city_area_km2"] * 0.45, 2)

        land_cover = normalize_land_cover(
            {
                "Built-up": raw_wc[50],
                "Vegetation": raw_wc[10] + raw_wc[20] + raw_wc[30] + raw_wc[40],
                "Water": raw_wc[80],
                "Bare Soil": raw_wc[60],
                "Mixed": other_area,
            }
        )

        # Parse zone stats
        zone_stats = {}
        zone_groups = (batch1.get("zone_grouped") or {}).get("groups") or []
        for g in zone_groups:
            zid = int(g["zone"]) if g.get("zone") is not None else 0
            zname = _ZONE_ID_TO_NAME.get(zid)
            means = g.get("mean") or []
            if zname and len(means) >= 3 and means[0] is not None:
                zone_stats[zname] = {
                    "lst": round(float(means[0]), 2),
                    "ndvi": round(float(means[1]), 3) if means[1] is not None else 0.0,
                    "albedo": round(float(means[2]), 3) if means[2] is not None else 0.0,
                }
        for zname in ("CBD", "Industrial", "Residential", "Suburban", "Parks", "Water"):
            zone_stats.setdefault(zname, {"lst": round(rural_lst, 2), "ndvi": avg_ndvi, "albedo": avg_albedo})

        # Diurnal MODIS (prefer outer_ring rural, fallback to rural_ring if empty)
        m_urb = batch1.get("modis_urb") or {}
        m_rur = batch1.get("modis_rur") or {}
        m_rur_fb = batch1.get("modis_rur_fb") or {}
        night_u = round(float(m_urb["MODIS_NIGHT"]), 2) if m_urb.get("MODIS_NIGHT") is not None else None
        raw_night_r = m_rur.get("MODIS_NIGHT") if m_rur.get("MODIS_NIGHT") is not None else m_rur_fb.get("MODIS_NIGHT")
        night_r = round(float(raw_night_r), 2) if raw_night_r is not None else None
        night_uhi = round(night_u - night_r, 2) if (night_u is not None and night_r is not None) else None

        raw_day_r = m_rur.get("MODIS_DAY") if m_rur.get("MODIS_DAY") is not None else m_rur_fb.get("MODIS_DAY")
        day_m_uhi = (
            round(float(m_urb["MODIS_DAY"]) - float(raw_day_r), 2)
            if (m_urb.get("MODIS_DAY") is not None and raw_day_r is not None)
            else None
        )

        # Batch 2: Exposed pop (> p90_lst), Hotspot sample, NDVI-LST scatter
        # Fetch FeatureCollections directly (wrapping in ee.Dictionary omits features).
        pop_exposed_d = ghsl_pop.updateMask(lst.gte(p90_lst)).reduceRegion(
            reducer=ee.Reducer.sum(), geometry=geometry, scale=100, maxPixels=1e9, bestEffort=True, tileScale=4
        )
        hotspot_fc = (
            img.select(["LST", "NDVI", "NDBI", "ALBEDO"])
            .addBands(zone_band)
            .addBands(ghsl_pop.multiply(100.0).rename("POP_KM2"))
            .updateMask(lst.gte(p90_lst).And(worldcover.neq(80)))
            .sample(region=geometry, scale=90, numPixels=1200, seed=42, geometries=True, tileScale=4)
        )
        scatter_fc = img.select(["NDVI", "LST"]).sample(
            region=geometry, scale=300, numPixels=300, seed=42, tileScale=4
        )

        with ThreadPoolExecutor(max_workers=3) as pool:
            pop_fut = pool.submit(pop_exposed_d.getInfo)
            hs_fut = pool.submit(hotspot_fc.getInfo)
            sc_fut = pool.submit(scatter_fc.getInfo)
            pop_exposed_res = pop_fut.result() or {}
            hotspots_res = hs_fut.result() or {}
            scatter_res = sc_fut.result() or {}

        total_pop = max(0, int(round(float(batch1["pop_total"]))) if batch1.get("pop_total") is not None else 0)
        exposed_pop_val = pop_exposed_res.get("POP")
        exposed_pop = max(0, int(round(float(exposed_pop_val))) if exposed_pop_val is not None else 0)
        exposed_pct = round((exposed_pop / total_pop) * 100.0, 1) if total_pop > 0 else 0.0

        # Parse hotspots + Spatial NMS + reverse geocode
        raw_candidates = []
        for f in hotspots_res.get("features", []):
            coords = (f.get("geometry") or {}).get("coordinates")
            props = f.get("properties") or {}
            if not coords or len(coords) < 2 or props.get("LST") is None:
                continue
            lst_v = float(props["LST"])
            anom = round(lst_v - rural_lst, 2)
            tier, tier_label = classify_severity_tier(anom)
            ndvi_v = round(float(props["NDVI"]), 3) if props.get("NDVI") is not None else None
            ndbi_v = round(float(props["NDBI"]), 3) if props.get("NDBI") is not None else None
            alb_v = round(float(props["ALBEDO"]), 3) if props.get("ALBEDO") is not None else None
            pop_d = round(float(props["POP_KM2"]), 1) if props.get("POP_KM2") is not None else 0.0
            zid = int(props["ZONE"]) if props.get("ZONE") is not None else 4
            zname = _ZONE_ID_TO_NAME.get(zid, "Mixed")
            raw_candidates.append(
                {
                    "lat": round(float(coords[1]), 5),
                    "lng": round(float(coords[0]), 5),
                    "lst": round(lst_v, 1),
                    "lst_anomaly": anom,
                    "severity_tier": tier,
                    "severity_label": tier_label,
                    "ndvi": ndvi_v,
                    "ndbi": ndbi_v,
                    "albedo": alb_v,
                    "zone": zname,
                    "pop_density": pop_d,
                    "heat_risk_score": compute_heat_risk_score(anom, pop_d, ndvi_v),
                }
            )

        hotspots = deduplicate_hotspots_nms(raw_candidates, bbox, top_k=8)
        for idx, h in enumerate(hotspots):
            loc = reverse_geocode(h["lat"], h["lng"]) if idx < 3 else None
            h["location"] = loc or f"{h['zone']} Sector #{idx + 1}"
            h["reason"] = explain_hotspot(
                h["zone"], h["lst"], rural_lst, h.get("ndvi"), h.get("ndbi"), h.get("albedo"), h.get("pop_density")
            )

        # Scatter + OLS Regression
        scatter_pts = []
        for f in scatter_res.get("features", []):
            props = f.get("properties") or {}
            if props.get("NDVI") is not None and props.get("LST") is not None:
                scatter_pts.append({"ndvi": round(float(props["NDVI"]), 3), "lst": round(float(props["LST"]), 2)})
        regression = compute_ndvi_lst_regression(scatter_pts)

        # Adaptive tile stretch & parallel getMapId minting
        lst_min = round(p2_lst, 1)
        lst_max = round(max(p98_lst, lst_min + 12.0), 1)
        night_min = round(lst_min - 11.0, 1)
        night_max = round(lst_max - 11.0, 1)

        tile_urls = self.mint_tile_urls(
            city_info,
            lst_min,
            lst_max,
            rural_lst,
            date_start,
            date_end,
            max_cloud_cover=used_cloud_cover,
        )

        return {
            "city": city_info["city"],
            "city_slug": slugify_city(city_info["city"]),
            "lat": lat_c,
            "lng": lng_c,
            "bbox": bbox,
            "uhi_intensity": uhi_intensity,
            "urban_lst": round(urban_lst, 2),
            "rural_lst": round(rural_lst, 2),
            "peak_lst": round(peak_lst, 2),
            "p90_lst": round(p90_lst, 2),
            "avg_ndvi": avg_ndvi,
            "avg_albedo": avg_albedo,
            "hotspot_count": len(hotspots),
            "zone_stats": zone_stats,
            "land_cover": land_cover,
            "hotspots": hotspots,
            "scatter": scatter_pts,
            "regression": regression,
            "tile_urls": tile_urls,
            "tile_vis": {
                "lst_min": lst_min,
                "lst_max": lst_max,
                "lst_palette": LST_PALETTE,
                "severity_labels": SEVERITY_LABELS,
                "severity_palette": SEVERITY_PALETTE,
                "ndvi_min": -0.2,
                "ndvi_max": 0.8,
                "albedo_min": 0.05,
                "albedo_max": 0.45,
                "night_min": night_min,
                "night_max": night_max,
                "before_period": "2015–2017",
                "after_period": f"{date_start[:4]}–{date_end[:4]}",
                "baseline_lst": round(baseline_lst, 2),
                "current_lst": round(urban_lst, 2),
                "decade_delta_c": decade_delta_c,
            },
            "diurnal": {
                "day_urban_lst": round(urban_lst, 2),
                "day_rural_lst": round(rural_lst, 2),
                "day_uhi_intensity": uhi_intensity,
                "night_urban_lst": night_u,
                "night_rural_lst": night_r,
                "night_uhi_intensity": night_uhi,
                "modis_day_uhi": day_m_uhi,
                "oasis_effect": uhi_intensity < 0.0,
            },
            "population_exposure": {
                "total_population": total_pop,
                "exposed_extreme_pop": exposed_pop,
                "exposed_pct": exposed_pct,
                "mean_pop_density_km2": round(float(batch1["pop_density"]), 1) if batch1.get("pop_density") is not None else 0.0,
                "mean_building_height_m": round(float(batch1["mean_height"]), 1) if batch1.get("mean_height") is not None else 0.0,
            },
            "provenance": {
                "data_mode": "live_gee",
                "provider_label": "Google Earth Engine (Live Multi-Sensor EO)",
                "warning": None,
                "sensors": [
                    "Landsat 8+9 C2 L2 (30m Thermal)",
                    "ESA WorldCover v200 (10m)",
                    "MODIS Terra+Aqua v061 (1km Day/Night)",
                    "JRC GHSL P2023A (Pop & Height)",
                    "SRTM / Copernicus GLO-30 DEM",
                ],
                "scene_count": int(counts.get("total") or 0),
                "landsat8_count": int(counts.get("l8") or 0),
                "landsat9_count": int(counts.get("l9") or 0),
                "date_start": date_start,
                "date_end": date_end,
                "lst_uncertainty_c": st_qa_c,
                "elevation_band_m": 150.0,
                "rural_reference_method": "Elevation-matched (±150m) non-urban 10km outer ring (Yale SUE-inspired)",
                "city_area_km2": city_info["city_area_km2"],
                "built_up_area_km2": built_up_area_km2,
                "max_cloud_cover": used_cloud_cover,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            },
        }

    def get_historical_trend(self, city_info: dict, years: list[int] | None = None) -> dict:
        with _gee_session_lock:
            return self._get_historical_trend_locked(city_info, years=years)

    def _get_historical_trend_locked(self, city_info: dict, years: list[int] | None = None) -> dict:
        self._init_ee()
        lat_c, lng_c = float(city_info["lat"]), float(city_info["lng"])
        if years is None:
            years = default_trend_years(lat_c, lng_c)

        geometry = _bbox_to_geometry(city_info["bbox"])
        worldcover = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map")
        urb_mask = worldcover.eq(50)
        sub_mask = worldcover.eq(40).Or(worldcover.eq(60))
        grn_mask = worldcover.eq(10).Or(worldcover.eq(20)).Or(worldcover.eq(30))

        _, _, season_label = get_peak_summer_window(lat_c, lng_c, years[-1])

        def _per_year(y_num):
            y = ee.Number(y_num).int()
            # Server-side exclusive upper bounds matching climate regime
            if 5.0 <= lat_c <= 32.0 and 65.0 <= lng_c <= 105.0:
                s_dt = ee.Date.fromYMD(y, 3, 1)
                e_dt = ee.Date.fromYMD(y, 6, 1)
            elif lat_c < 0.0:
                s_dt = ee.Date.fromYMD(y.subtract(1), 12, 1)
                e_dt = ee.Date.fromYMD(y, 3, 1)
            else:
                s_dt = ee.Date.fromYMD(y, 6, 1)
                e_dt = ee.Date.fromYMD(y, 9, 1)

            col = (
                ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
                .merge(ee.ImageCollection("LANDSAT/LC09/C02/T1_L2"))
                .filterBounds(geometry)
                .filterDate(s_dt, e_dt)
                .filter(ee.Filter.lt("CLOUD_COVER", 40))
                .map(_preprocess_landsat_c2_l2)
            )
            sc = col.size()
            med = ee.Image(
                ee.Algorithms.If(
                    sc.gt(0),
                    col.median().select("LST"),
                    ee.Image.constant(0).rename("LST").updateMask(0),
                )
            )
            u_val = ee.Algorithms.If(
                sc.gt(0),
                med.updateMask(urb_mask).reduceRegion(ee.Reducer.mean(), geometry, 150, maxPixels=1e8, bestEffort=True).get("LST"),
                None,
            )
            s_val = ee.Algorithms.If(
                sc.gt(0),
                med.updateMask(sub_mask).reduceRegion(ee.Reducer.mean(), geometry, 150, maxPixels=1e8, bestEffort=True).get("LST"),
                None,
            )
            g_val = ee.Algorithms.If(
                sc.gt(0),
                med.updateMask(grn_mask).reduceRegion(ee.Reducer.mean(), geometry, 150, maxPixels=1e8, bestEffort=True).get("LST"),
                None,
            )
            return ee.Dictionary({"year": y, "urban": u_val, "suburban": s_val, "green": g_val, "scene_count": sc})

        raw_list = ee.List(years).map(_per_year).getInfo() or []
        trend = []
        for item in raw_list:
            u = round(float(item["urban"]), 2) if item.get("urban") is not None else None
            s = round(float(item["suburban"]), 2) if item.get("suburban") is not None else None
            g = round(float(item["green"]), 2) if item.get("green") is not None else None
            suhi = round(u - g, 2) if (u is not None and g is not None) else None
            trend.append(
                {
                    "year": int(item["year"]),
                    "urban": u,
                    "suburban": s,
                    "green": g,
                    "suhi": suhi,
                    "scene_count": int(item["scene_count"]) if item.get("scene_count") is not None else 0,
                }
            )

        rate, p_val = compute_linear_warming_trend(trend)
        return {
            "city": city_info["city"],
            "trend": trend,
            "warming_rate_per_decade_c": rate,
            "p_value": p_val,
            "season_window": season_label,
            "provenance_mode": "live_gee",
        }

    def get_seasonal_data(self, city_info: dict, year: int = 2024) -> dict:
        with _gee_session_lock:
            return self._get_seasonal_data_locked(city_info, year=year)

    def _get_seasonal_data_locked(self, city_info: dict, year: int = 2024) -> dict:
        self._init_ee()
        lat_c = float(city_info["lat"])
        lng_c = float(city_info["lng"])
        geometry = _bbox_to_geometry(city_info["bbox"])
        rural_ring = geometry.buffer(10_000)
        outer_ring = rural_ring.difference(geometry)

        worldcover = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map")
        dem = _get_dem(lat_c)
        urb_mask = worldcover.eq(50)
        rural_land_mask = worldcover.eq(10).Or(worldcover.eq(20)).Or(worldcover.eq(30)).Or(worldcover.eq(40)).Or(worldcover.eq(60))

        urb_elev_dict = dem.updateMask(urb_mask).reduceRegion(
            reducer=ee.Reducer.median(),
            geometry=geometry,
            scale=250,
            maxPixels=1e8,
            bestEffort=True,
        )
        urb_elev_val = urb_elev_dict.get("ELEV")
        urb_elev = ee.Number(
            ee.Algorithms.If(ee.Algorithms.IsEqual(urb_elev_val, None), 50, urb_elev_val)
        )
        rur_mask = rural_land_mask.And(dem.subtract(urb_elev).abs().lte(150.0))

        regime, windows = get_climate_seasons(lat_c, lng_c, year)

        def _per_season(w):
            d = ee.Dictionary(w)
            end_excl = ee.Date(d.get("end")).advance(1, "day")
            col, _, _ = _merged_landsat_collection(rural_ring, d.get("start"), end_excl, max_cloud_cover=45)
            sc = col.size()
            med = ee.Image(
                ee.Algorithms.If(
                    sc.gt(0),
                    col.median().select(["LST", "NDVI"]),
                    ee.Image.constant([0, 0]).rename(["LST", "NDVI"]).updateMask(0),
                )
            )
            u_lst = ee.Algorithms.If(
                sc.gt(0),
                med.select("LST").updateMask(urb_mask).reduceRegion(ee.Reducer.mean(), geometry, 150, maxPixels=1e8, bestEffort=True).get("LST"),
                None,
            )
            r_lst = ee.Algorithms.If(
                sc.gt(0),
                med.select("LST").updateMask(rur_mask).reduceRegion(ee.Reducer.mean(), outer_ring, 200, maxPixels=1e8, bestEffort=True).get("LST"),
                None,
            )
            c_ndvi = ee.Algorithms.If(
                sc.gt(0),
                med.select("NDVI").reduceRegion(ee.Reducer.mean(), geometry, 150, maxPixels=1e8, bestEffort=True).get("NDVI"),
                None,
            )
            return ee.Dictionary(
                {
                    "season": d.get("season"),
                    "start": d.get("start"),
                    "end": d.get("end"),
                    "lst": u_lst,
                    "rural_lst": r_lst,
                    "ndvi": c_ndvi,
                    "scene_count": sc,
                }
            )

        raw = ee.List(windows).map(_per_season).getInfo() or []
        seasons = []
        for row in raw:
            u = round(float(row["lst"]), 2) if row.get("lst") is not None else None
            r = round(float(row["rural_lst"]), 2) if row.get("rural_lst") is not None else None
            seasons.append(
                {
                    "season": row["season"],
                    "lst": u,
                    "rural_lst": r,
                    "uhi_intensity": round(u - r, 2) if (u is not None and r is not None) else None,
                    "ndvi": round(float(row["ndvi"]), 3) if row.get("ndvi") is not None else None,
                    "scene_count": int(row["scene_count"]) if row.get("scene_count") is not None else 0,
                    "start": row["start"],
                    "end": row["end"],
                }
            )

        return {
            "city": city_info["city"],
            "year": year,
            "climate_regime": regime,
            "seasons": seasons,
            "provenance_mode": "live_gee",
        }

    def inspect_point(
        self,
        city_info: dict,
        lat: float,
        lng: float,
        context: Optional[dict | float] = None,
    ) -> dict:
        with _gee_session_lock:
            return self._inspect_point_locked(city_info, lat, lng, context=context)

    def _inspect_point_locked(
        self,
        city_info: dict,
        lat: float,
        lng: float,
        context: Optional[dict | float] = None,
    ) -> dict:
        self._init_ee()
        if isinstance(context, dict) and context.get("rural_lst") is not None:
            rural_baseline = float(context["rural_lst"])
        elif isinstance(context, (int, float)):
            rural_baseline = float(context)
        else:
            rural_baseline = 34.0

        pt = ee.Geometry.Point([lng, lat]).buffer(45)
        today_date = datetime.now(timezone.utc).date()
        now_year = today_date.year
        end_excl = next_day_iso(today_date.isoformat())

        col, _, _ = _merged_landsat_collection(
            pt.buffer(500), f"{now_year - 2}-01-01", end_excl, max_cloud_cover=45
        )
        scene_count = int(col.size().getInfo() or 0)
        if scene_count == 0:
            col, _, _ = _merged_landsat_collection(
                pt.buffer(500), f"{now_year - 3}-01-01", end_excl, max_cloud_cover=60
            )
            scene_count = int(col.size().getInfo() or 0)

        wc = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map").rename("WC")
        dem = _get_dem(lat)
        bh = ee.Image("JRC/GHSL/P2023A/GHS_BUILT_H/2018").select("built_height").unmask(0).rename("HEIGHT")
        pop = ee.Image("JRC/GHSL/P2023A/GHS_POP/2020").select("population_count").unmask(0).multiply(100.0).rename("POP_KM2")

        if scene_count == 0:
            static_vals = (
                ee.Image.cat([wc, dem, bh, pop])
                .reduceRegion(reducer=ee.Reducer.first(), geometry=pt, scale=30)
                .getInfo()
            ) or {}
            wc_code = int(static_vals["WC"]) if static_vals.get("WC") is not None else 50
            if wc_code == 80:
                zname = "Water"
            elif wc_code in (10, 20, 30):
                zname = "Parks"
            elif wc_code == 50:
                zname = "Residential"
            else:
                zname = "Suburban"
            tier, label = classify_severity_tier(0.0)
            pop_d = round(float(static_vals["POP_KM2"]), 1) if static_vals.get("POP_KM2") is not None else 0.0
            loc = reverse_geocode(lat, lng) or f"{zname} Point"
            return {
                "lat": round(lat, 5),
                "lng": round(lng, 5),
                "location": loc,
                "lst": round(rural_baseline, 2),
                "lst_anomaly": 0.0,
                "severity_tier": tier,
                "severity_label": label,
                "ndvi": None,
                "ndbi": None,
                "mndwi": None,
                "albedo": None,
                "emissivity": None,
                "land_cover_class": _WORLDCOVER_NAMES.get(wc_code, "Mixed"),
                "zone": zname,
                "elevation_m": round(float(static_vals["ELEV"]), 1) if static_vals.get("ELEV") is not None else None,
                "building_height_m": round(float(static_vals["HEIGHT"]), 1) if static_vals.get("HEIGHT") is not None else None,
                "pop_density_km2": pop_d,
                "data_mode": "live_gee",
                "explanation": "No cloud-free Landsat 8/9 thermal scenes were available at this coordinate; static land-cover and exposure layers are shown.",
            }

        img = col.median()
        zone_b = _build_zone_band(wc, bh, img.select("NDVI"), img.select("NDBI"), img.select("MNDWI"))

        vals = (
            img.addBands([wc, dem, bh, pop, zone_b])
            .reduceRegion(reducer=ee.Reducer.first(), geometry=pt, scale=30)
            .getInfo()
        ) or {}

        lst_v = float(vals["LST"]) if vals.get("LST") is not None else rural_baseline
        anom = round(lst_v - rural_baseline, 2)
        tier, label = classify_severity_tier(anom)
        wc_code = int(vals["WC"]) if vals.get("WC") is not None else 50
        zid = int(vals["ZONE"]) if vals.get("ZONE") is not None else 4
        zname = _ZONE_ID_TO_NAME.get(zid, "Mixed")
        ndvi_v = round(float(vals["NDVI"]), 3) if vals.get("NDVI") is not None else None
        ndbi_v = round(float(vals["NDBI"]), 3) if vals.get("NDBI") is not None else None
        mndwi_v = round(float(vals["MNDWI"]), 3) if vals.get("MNDWI") is not None else None
        alb_v = round(float(vals["ALBEDO"]), 3) if vals.get("ALBEDO") is not None else None
        emis_v = round(float(vals["EMIS"]), 4) if vals.get("EMIS") is not None else None
        pop_d = round(float(vals["POP_KM2"]), 1) if vals.get("POP_KM2") is not None else 0.0
        loc = reverse_geocode(lat, lng) or f"{zname} Point"

        return {
            "lat": round(lat, 5),
            "lng": round(lng, 5),
            "location": loc,
            "lst": round(lst_v, 2),
            "lst_anomaly": anom,
            "severity_tier": tier,
            "severity_label": label,
            "ndvi": ndvi_v,
            "ndbi": ndbi_v,
            "mndwi": mndwi_v,
            "albedo": alb_v,
            "emissivity": emis_v,
            "land_cover_class": _WORLDCOVER_NAMES.get(wc_code, "Mixed"),
            "zone": zname,
            "elevation_m": round(float(vals["ELEV"]), 1) if vals.get("ELEV") is not None else None,
            "building_height_m": round(float(vals["HEIGHT"]), 1) if vals.get("HEIGHT") is not None else None,
            "pop_density_km2": pop_d,
            "data_mode": "live_gee",
            "explanation": explain_hotspot(zname, lst_v, rural_baseline, ndvi_v, ndbi_v, alb_v, pop_d),
        }


def _merged_landsat_c2_compat(geometry: ee.Geometry, start_date: str, end_date: str):
    return _merged_landsat_collection(geometry, start_date, end_date, max_cloud_cover=40)
