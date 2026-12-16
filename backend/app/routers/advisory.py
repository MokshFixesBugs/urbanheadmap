"""AI cooling advisory endpoint."""
import asyncio
from fastapi import APIRouter, Request

from app.limiter import limiter
from app.routers.analysis import run_full_analysis
from app.schemas import SuggestRequest, SuggestionsResponse
from app.services.gemini_service import get_cooling_advisory

router = APIRouter(tags=["advisory"])


@router.post("/api/suggest", response_model=SuggestionsResponse)
@limiter.limit("10/minute")
async def suggest_cooling(request: Request, body: SuggestRequest):
    """Return structured Gemini AI (or deterministic scientific fallback) cooling advisories."""
    if body.data is None:
        telemetry = await run_full_analysis(body.city)
        trusted = True
    else:
        telemetry = body.data
        trusted = False

    return await asyncio.to_thread(
        get_cooling_advisory,
        body.city,
        telemetry,
        trusted_server_data=trusted,
        force_refresh=body.force_refresh,
    )
