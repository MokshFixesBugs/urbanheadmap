"""Worldwide city autocomplete endpoint."""
import asyncio
from fastapi import APIRouter, Query

from app.schemas import GeocodeResponse
from app.services.geocoding import search_cities

router = APIRouter(tags=["geocoding"])


@router.get("/api/geocode", response_model=GeocodeResponse)
async def geocode_autocomplete(
    q: str = Query(..., min_length=2, max_length=120),
    limit: int = Query(6, ge=1, le=10),
):
    """Return worldwide city suggestions backed by cached Nominatim."""
    results = await asyncio.to_thread(search_cities, q, limit)
    return {"query": q, "results": results}
