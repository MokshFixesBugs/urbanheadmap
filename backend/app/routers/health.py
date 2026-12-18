"""Health and readiness endpoint."""
from fastapi import APIRouter, Request

from app import __version__
from app.cache import get_cache
from app.config import get_settings
from app.limiter import limiter
from app.request_keys import (
    get_effective_gemini_keys,
    get_effective_gemini_models,
    get_effective_gee_projects,
)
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

    effective_gemini = dict(get_effective_gemini_keys())
    primary_model, _ = get_effective_gemini_models()
    effective_gee = dict(get_effective_gee_projects())

    return {
        "status": status,
        "version": __version__,
        "data_mode": gee["data_mode"],
        "configured_mode": settings.data_mode,
        "gee_configured": gee["gee_configured"],
        "gee_ready": gee["gee_ready"],
        "gee_fallback_configured": "fallback" in effective_gee,
        "gee_active_slot": gee.get("gee_active_slot"),
        "gee_error": gee["gee_error"],
        "gemini_configured": bool(effective_gemini),
        "gemini_fallback_configured": "fallback" in effective_gemini,
        "gemini_model": primary_model,
        "cache": cache_stats,
    }
