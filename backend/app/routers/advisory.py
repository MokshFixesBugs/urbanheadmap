"""AI cooling advisory endpoint."""
import asyncio
from fastapi import APIRouter

from app.schemas import SuggestRequest, SuggestionsResponse
from app.services.gemini_service import get_cooling_advisory

router = APIRouter(tags=["advisory"])


@router.post("/api/suggest", response_model=SuggestionsResponse)
async def suggest_cooling(body: SuggestRequest):
    """Return structured Gemini AI (or deterministic scientific fallback) cooling advisories."""
    return await asyncio.to_thread(get_cooling_advisory, body.city.strip(), body.data)
