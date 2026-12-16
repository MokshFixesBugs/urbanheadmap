"""Health and readiness endpoint."""
from fastapi import APIRouter

from app import __version__
from app.cache import get_cache
from app.config import get_settings
from app.schemas import HealthResponse
from app.services.satellite import get_gee_status

router = APIRouter(tags=["health"])


@router.get("/api/health", response_model=HealthResponse)
def health_check():
    """Return service readiness, EO provider mode, Gemini configuration, and cache stats."""
    settings = get_settings()
    gee = get_gee_status()
    status = "ok"
    if settings.data_mode == "gee" and not gee["gee_ready"]:
        status = "degraded"

    return {
        "status": status,
        "version": __version__,
        "data_mode": gee["data_mode"],
        "configured_mode": settings.data_mode,
        "gee_configured": gee["gee_configured"],
        "gee_ready": gee["gee_ready"],
        "gee_error": gee["gee_error"],
        "gemini_configured": bool((settings.gemini_api_key or "").strip()),
        "gemini_model": settings.gemini_model,
        "cache": get_cache().stats(),
    }
