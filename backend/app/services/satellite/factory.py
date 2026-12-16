"""Factory selecting Live GEE or Scientific Fallback Satellite provider with circuit breaker."""
from __future__ import annotations

import logging
import threading
import time

from app.config import get_settings
from app.services.satellite.fallback_provider import FallbackSatelliteProvider
from app.services.satellite.gee_provider import LiveGEEProvider, initialize_gee

logger = logging.getLogger("uhi.satellite.factory")

_GEE_RETRY_COOLDOWN_S = 120.0
_gee_state_lock = threading.Lock()
_last_gee_error: str | None = None
_last_gee_fail_ts: float = 0.0


def reset_gee_circuit_breaker() -> None:
    """Clear negative-cache GEE circuit breaker state (intended for tests)."""
    global _last_gee_error, _last_gee_fail_ts
    with _gee_state_lock:
        _last_gee_error = None
        _last_gee_fail_ts = 0.0


def _sanitize_gee_error(exc: Exception) -> str:
    msg = str(exc).lower()
    if "not configured" in msg:
        return "GEE_PROJECT is not configured in backend/.env"
    return "GEE initialization failed (check Earth Engine credentials)"


def get_satellite_provider():
    """Return active SatelliteProvider respecting DATA_MODE (auto | gee | fallback)."""
    global _last_gee_error, _last_gee_fail_ts
    settings = get_settings()

    if settings.data_mode == "fallback":
        return FallbackSatelliteProvider(reason="forced_fallback")

    project_id = (settings.gee_project or "").strip()
    if settings.data_mode == "gee":
        if not project_id:
            raise RuntimeError("DATA_MODE=gee requires GEE_PROJECT to be set in backend/.env.")
        provider = LiveGEEProvider(project_id)
        with _gee_state_lock:
            _last_gee_error = None
            _last_gee_fail_ts = 0.0
        return provider

    # DATA_MODE == "auto"
    if not project_id:
        with _gee_state_lock:
            _last_gee_error = "GEE_PROJECT is not configured in backend/.env"
        return FallbackSatelliteProvider(reason="gee_unconfigured")

    with _gee_state_lock:
        if _last_gee_fail_ts > 0.0 and (time.monotonic() - _last_gee_fail_ts) < _GEE_RETRY_COOLDOWN_S:
            return FallbackSatelliteProvider(reason="gee_unavailable")

    try:
        provider = LiveGEEProvider(project_id)
        with _gee_state_lock:
            _last_gee_error = None
            _last_gee_fail_ts = 0.0
        return provider
    except Exception as exc:
        sanitized = _sanitize_gee_error(exc)
        with _gee_state_lock:
            _last_gee_error = sanitized
            _last_gee_fail_ts = time.monotonic()
        logger.warning("GEE unavailable in auto mode (%s); switching to fallback_demo.", exc)
        return FallbackSatelliteProvider(reason="gee_unavailable")


def get_gee_status() -> dict:
    """Inspect current GEE readiness for /api/health without breaking or leaking credentials."""
    global _last_gee_error, _last_gee_fail_ts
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

    if settings.data_mode == "auto":
        with _gee_state_lock:
            if _last_gee_fail_ts > 0.0 and (time.monotonic() - _last_gee_fail_ts) < _GEE_RETRY_COOLDOWN_S:
                return {
                    "data_mode": "fallback_demo",
                    "gee_configured": True,
                    "gee_ready": False,
                    "gee_error": _last_gee_error or "GEE initialization failed (cooldown active)",
                }

    try:
        initialize_gee(project_id)
        with _gee_state_lock:
            _last_gee_error = None
            _last_gee_fail_ts = 0.0
        return {
            "data_mode": "live_gee",
            "gee_configured": True,
            "gee_ready": True,
            "gee_error": None,
        }
    except Exception as exc:
        sanitized = _sanitize_gee_error(exc)
        logger.warning("GEE healthcheck initialization failed: %s", exc)
        with _gee_state_lock:
            _last_gee_error = sanitized
            _last_gee_fail_ts = time.monotonic()
        return {
            "data_mode": "fallback_demo" if settings.data_mode == "auto" else "live_gee",
            "gee_configured": True,
            "gee_ready": False,
            "gee_error": sanitized,
        }
