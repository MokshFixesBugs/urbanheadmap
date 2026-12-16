"""Mitigation simulation endpoint reading cached city context."""
from fastapi import APIRouter, Query

from app.routers.analysis import run_full_analysis
from app.schemas import SimulationResponse
from app.services.mitigation_engine import simulate_mitigation

router = APIRouter(tags=["mitigation"])


@router.get("/api/simulate", response_model=SimulationResponse)
async def simulate_mitigation_endpoint(
    city: str = Query(..., min_length=1, max_length=160),
    greenPct: float = Query(0.0, ge=0.0, le=50.0),
    roofPct: float = Query(0.0, ge=0.0, le=80.0),
    waterPct: float = Query(0.0, ge=0.0, le=30.0),
):
    """Run EPA/Santamouris diminishing-returns simulation using cached city parameters."""
    city_data = await run_full_analysis(city)
    prov = city_data.get("provenance") or {}
    wx = city_data.get("weather") or {}
    rh = wx.get("relative_humidity_pct")
    sim = simulate_mitigation(
        uhi_intensity=city_data["uhi_intensity"],
        green_pct=greenPct,
        roof_pct=roofPct,
        water_pct=waterPct,
        built_up_area_km2=float(prov.get("built_up_area_km2") or 120.0),
        avg_ndvi=float(city_data.get("avg_ndvi") or 0.20),
        relative_humidity_pct=float(rh if rh is not None else 55.0),
    )
    return {**sim, "city": city_data["city"]}
