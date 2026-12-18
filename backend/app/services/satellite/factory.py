"""Factory selecting Live GEE or Scientific Fallback Satellite provider with primary->fallback & circuit breaker."""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional

from app.config import get_settings
from app.request_keys import (
    get_effective_gee_credentials_json,
    get_effective_gee_projects,
    has_request_gee_overrides,
)
from app.services.satellite.fallback_provider import FallbackSatelliteProvider
from app.services.satellite.gee_provider import LiveGEEProvider, initialize_gee
from app.services.security import redact_secrets

logger = logging.getLogger("uhi.satellite.factory")

_GEE_RETRY_COOLDOWN_S = 120.0
_gee_state_lock = threading.Lock()
_last_gee_error: str | None = None
_last_gee_fail_ts: float = 0.0
_active_gee_slot: Optional[str] = None


def reset_gee_circuit_breaker() -> None:
    """Clear negative-cache GEE circuit breaker state (intended for tests & runtime key reload)."""
    global _last_gee_error, _last_gee_fail_ts, _active_gee_slot
    with _gee_state_lock:
        _last_gee_error = None
        _last_gee_fail_ts = 0.0
        _active_gee_slot = None


def _sanitize_gee_error(exc: Exception) -> str:
    msg = str(exc).lower()
    if "not configured" in msg:
        return "GEE_PROJECT is not configured in backend/.env"
    return "GEE initialization failed (check Earth Engine credentials)"


def _init_gee_with_optional_creds(project_id: str, credentials_json: str = "") -> None:
    if credentials_json:
        initialize_gee(project_id, credentials_json)
    else:
        initialize_gee(project_id)


def _build_live_provider(project_id: str, credentials_json: str = "") -> LiveGEEProvider:
    if credentials_json:
        return LiveGEEProvider(project_id, credentials_json)
    return LiveGEEProvider(project_id)


def verify_gee_project(project_id: str, credentials_json: str = "") -> tuple[bool, str]:
    """Verify Earth Engine initialization against a specific Cloud Project ID."""
    clean_proj = (project_id or "").strip()
    clean_creds = (credentials_json or "").strip()
    if not clean_proj:
        return False, "GEE project ID is not configured."
    try:
        _init_gee_with_optional_creds(clean_proj, clean_creds)
        return True, "Earth Engine initialized successfully."
    except Exception as exc:
        return False, _sanitize_gee_error(exc)


def get_satellite_provider():
    """Return active SatelliteProvider respecting DATA_MODE (auto | gee | fallback) and primary->fallback project."""
    global _last_gee_error, _last_gee_fail_ts, _active_gee_slot
    settings = get_settings()

    if settings.data_mode == "fallback":
        return FallbackSatelliteProvider(reason="forced_fallback")

    projects = get_effective_gee_projects()
    creds_json = get_effective_gee_credentials_json()
    is_request_override = has_request_gee_overrides()

    if settings.data_mode == "gee":
        if not projects:
            raise RuntimeError("DATA_MODE=gee requires GEE_PROJECT to be set in backend/.env.")
        last_exc: Exception | None = None
        for slot, project_id in projects:
            try:
                provider = _build_live_provider(project_id, creds_json)
                if not is_request_override:
                    with _gee_state_lock:
                        _last_gee_error = None
                        _last_gee_fail_ts = 0.0
                        _active_gee_slot = slot
                return provider
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "GEE %s project failed in gee mode (%s); trying next project",
                    slot,
                    redact_secrets(exc, project_id),
                )
        if not is_request_override:
            with _gee_state_lock:
                _active_gee_slot = None
        assert last_exc is not None
        raise last_exc

    # DATA_MODE == "auto"
    if not projects:
        if not is_request_override:
            with _gee_state_lock:
                _last_gee_error = "GEE_PROJECT is not configured in backend/.env"
                _active_gee_slot = None
        return FallbackSatelliteProvider(reason="gee_unconfigured")

    if not is_request_override:
        with _gee_state_lock:
            if _last_gee_fail_ts > 0.0 and (time.monotonic() - _last_gee_fail_ts) < _GEE_RETRY_COOLDOWN_S:
                return FallbackSatelliteProvider(reason="gee_unavailable")

    last_exc = None
    for slot, project_id in projects:
        try:
            provider = _build_live_provider(project_id, creds_json)
            if not is_request_override:
                with _gee_state_lock:
                    _last_gee_error = None
                    _last_gee_fail_ts = 0.0
                    _active_gee_slot = slot
            return provider
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "GEE %s project unavailable in auto mode (%s); checking fallback",
                slot,
                redact_secrets(exc, project_id),
            )

    sanitized = _sanitize_gee_error(last_exc or RuntimeError("GEE unavailable"))
    if not is_request_override:
        with _gee_state_lock:
            _last_gee_error = sanitized
            _last_gee_fail_ts = time.monotonic()
            _active_gee_slot = None
    return FallbackSatelliteProvider(reason="gee_unavailable")


def get_gee_status() -> dict:
    """Inspect current GEE readiness for /api/health without breaking or leaking credentials."""
    global _last_gee_error, _last_gee_fail_ts, _active_gee_slot
    settings = get_settings()
    projects = get_effective_gee_projects()
    creds_json = get_effective_gee_credentials_json()
    is_request_override = has_request_gee_overrides()

    if settings.data_mode == "fallback":
        return {
            "data_mode": "fallback_demo",
            "gee_configured": bool(projects),
            "gee_ready": False,
            "gee_active_slot": None,
            "gee_error": "DATA_MODE forced to fallback",
        }

    if not projects:
        return {
            "data_mode": "fallback_demo",
            "gee_configured": False,
            "gee_ready": False,
            "gee_active_slot": None,
            "gee_error": "GEE_PROJECT is not configured in backend/.env",
        }

    if settings.data_mode == "auto" and not is_request_override:
        with _gee_state_lock:
            if _last_gee_fail_ts > 0.0 and (time.monotonic() - _last_gee_fail_ts) < _GEE_RETRY_COOLDOWN_S:
                return {
                    "data_mode": "fallback_demo",
                    "gee_configured": True,
                    "gee_ready": False,
                    "gee_active_slot": None,
                    "gee_error": _last_gee_error or "GEE initialization failed (cooldown active)",
                }

    last_exc: Exception | None = None
    for slot, project_id in projects:
        try:
            _init_gee_with_optional_creds(project_id, creds_json)
            if not is_request_override:
                with _gee_state_lock:
                    _last_gee_error = None
                    _last_gee_fail_ts = 0.0
                    _active_gee_slot = slot
            return {
                "data_mode": "live_gee",
                "gee_configured": True,
                "gee_ready": True,
                "gee_active_slot": slot,
                "gee_error": None,
            }
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "GEE %s healthcheck initialization failed: %s",
                slot,
                redact_secrets(exc, project_id),
            )

    sanitized = _sanitize_gee_error(last_exc or RuntimeError("GEE initialization failed"))
    if not is_request_override:
        with _gee_state_lock:
            _last_gee_error = sanitized
            _last_gee_fail_ts = time.monotonic()
            _active_gee_slot = None
    return {
        "data_mode": "fallback_demo" if settings.data_mode == "auto" else "live_gee",
        "gee_configured": True,
        "gee_ready": False,
        "gee_active_slot": None,
        "gee_error": sanitized,
    }
