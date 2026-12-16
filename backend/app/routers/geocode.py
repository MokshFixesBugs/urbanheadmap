"""Worldwide city autocomplete endpoint."""
import asyncio
from fastapi import APIRouter, HTTPException, Query, Request

from app.limiter import limiter
from app.schemas import GeocodeResponse
from app.services.geocoding import search_cities

router = APIRouter(tags=["geocoding"])


@router.get("/api/geocode", response_model=GeocodeResponse)
@limiter.limit("60/minute")
async def geocode_autocomplete(
    request: Request,
    q: str = Query(..., min_length=2, max_length=120),
    limit: int = Query(6, ge=1, le=10),
):
    """Return worldwide city suggestions backed by cached Nominatim."""
    clean_q = q.strip()
    if len(clean_q) < 2:
        raise HTTPException(status_code=422, detail="Query must contain at least 2 non-whitespace characters")
    results = await asyncio.to_thread(search_cities, clean_q, limit)
    return {"query": clean_q, "results": results}
