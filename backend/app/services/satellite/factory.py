"""Factory selecting Live GEE or Scientific Fallback Satellite provider."""
from __future__ import annotations

import logging
import threading

from app.config import get_settings
from app.services.satellite.fallback_provider import FallbackSatelliteProvider
from app.services.satellite.gee_provider import LiveGEEProvider, initialize_gee

logger = logging.getLogger("uhi.satellite.factory")

_gee_state_lock = threading.Lock()
_last_gee_error: str | None = None


def get_satellite_provider():
    """Return active SatelliteProvider respecting DATA_MODE (auto | gee | fallback)."""
    global _last_gee_error
    settings = get_settings()

    if settings.data_mode == "fallback":
        return FallbackSatelliteProvider()

    project_id = (settings.gee_project or "").strip()
    if settings.data_mode == "gee":
        if not project_id:
            raise RuntimeError("DATA_MODE=gee requires GEE_PROJECT to be set in backend/.env.")
        provider = LiveGEEProvider(project_id)
        with _gee_state_lock:
            _last_gee_error = None
        return provider

    # DATA_MODE == "auto"
    if not project_id:
        with _gee_state_lock:
            _last_gee_error = "GEE_PROJECT is not set in backend/.env"
        return FallbackSatelliteProvider()

    try:
        provider = LiveGEEProvider(project_id)
        with _gee_state_lock:
            _last_gee_error = None
        return provider
    except Exception as exc:
        with _gee_state_lock:
            _last_gee_error = str(exc)
        logger.warning("GEE unavailable in auto mode (%s); switching to fallback_demo.", exc)
        return FallbackSatelliteProvider()


def get_gee_status() -> dict:
    """Inspect current GEE readiness for /api/health without breaking if unconfigured."""
    global _last_gee_error
    settings = get_settings()
    project_id = (settings.gee_project or "").strip()

    if settings.data_mode == "fallback":
        return {
            "data_mode": "fallback_demo",
            "gee_configured": bool(project_id),
            "gee_ready": False,
            "gee_error": "DATA_MODE forced to fallback",
        }

    if not project_id:
        return {
            "data_mode": "fallback_demo",
            "gee_configured": False,
            "gee_ready": False,
            "gee_error": "GEE_PROJECT is not configured in backend/.env",
        }

    try:
        initialize_gee(project_id)
        with _gee_state_lock:
            _last_gee_error = None
        return {
            "data_mode": "live_gee",
            "gee_configured": True,
            "gee_ready": True,
            "gee_error": None,
        }
    except Exception as exc:
        with _gee_state_lock:
            _last_gee_error = str(exc)
        return {
            "data_mode": "fallback_demo" if settings.data_mode == "auto" else "live_gee",
            "gee_configured": True,
            "gee_ready": False,
            "gee_error": str(exc),
        }
