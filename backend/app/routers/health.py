"""Health and readiness endpoint."""
from fastapi import APIRouter, Request

from app import __version__
from app.cache import get_cache
from app.config import get_settings
from app.limiter import limiter
from app.schemas import HealthResponse
from app.services.satellite import get_gee_status

router = APIRouter(tags=["health"])


@router.get("/api/health", response_model=HealthResponse)
@limiter.exempt
def health_check(request: Request):
    """Return service readiness, EO provider mode, Gemini configuration, and sanitized cache stats."""
    settings = get_settings()
    gee = get_gee_status()
    status = "ok"
    if settings.data_mode == "gee" and not gee["gee_ready"]:
        status = "degraded"

    cache_stats = dict(get_cache().stats())
    cache_stats.pop("db_path", None)

    return {
        "status": status,
        "version": __version__,
        "data_mode": gee["data_mode"],
        "configured_mode": settings.data_mode,
        "gee_configured": gee["gee_configured"],
        "gee_ready": gee["gee_ready"],
        "gee_fallback_configured": bool((settings.gee_fallback_project or "").strip()),
        "gee_active_slot": gee.get("gee_active_slot"),
        "gee_error": gee["gee_error"],
        "gemini_configured": bool(settings.gemini_api_keys()),
        "gemini_fallback_configured": bool((settings.gemini_fallback_api_key or "").strip()),
        "gemini_model": settings.gemini_model,
        "cache": cache_stats,
    }
