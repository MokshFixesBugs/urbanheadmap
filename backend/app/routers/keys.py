"""Secure API Keys status, persistence (.env), and live verification endpoints."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response

from app.config import get_settings
from app.limiter import limiter
from app.schemas import (
    ApiKeysStatusResponse,
    UpdateApiKeysRequest,
    UpdateApiKeysResponse,
    VerifyApiKeysResponse,
)
from app.services.env_store import get_keys_status_snapshot, update_managed_keys
from app.services.gemini_service import verify_gemini_key
from app.services.satellite.factory import (
    reset_gee_circuit_breaker,
    verify_gee_project,
)
from app.services.satellite.gee_provider import reset_initialized_gee_project
from app.services.security import is_allowed_origin, is_local_request, verify_admin_token

router = APIRouter(tags=["keys"])

_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
}


def _apply_no_store(response: Response) -> None:
    for k, v in _NO_STORE_HEADERS.items():
        response.headers[k] = v


def _write_policy_for_request(request: Request) -> tuple[bool, Optional[str], bool]:
    """Determine whether the current caller may modify API keys via the web UI."""
    settings = get_settings()
    requires_token = bool((settings.api_keys_admin_token or "").strip())

    if not settings.api_keys_ui_enabled:
        return (
            False,
            "API key updates via web UI are disabled by server policy (API_KEYS_UI_ENABLED=false).",
            requires_token,
        )

    if requires_token:
        return True, None, True

    if not settings.api_keys_allow_remote and not is_local_request(request):
        return (
            False,
            "Remote API key updates are blocked. Configure API_KEYS_ADMIN_TOKEN in backend/.env or manage keys from localhost.",
            False,
        )

    return True, None, False


def _enforce_mutating_guards(request: Request) -> None:
    """Enforce CSRF header, Origin allowlist, write policy, and optional X-Admin-Token."""
    settings = get_settings()

    if (request.headers.get("x-uhi-requested-with") or "").strip().lower() != "fetch":
        raise HTTPException(
            status_code=403,
            detail="Missing required CSRF protection header (X-UHI-Requested-With).",
        )

    if not is_allowed_origin(request, settings.cors_origin_list()):
        raise HTTPException(
            status_code=403,
            detail="Origin is not allowed to modify API key configuration.",
        )

    writable, reason, requires_token = _write_policy_for_request(request)
    if not writable:
        raise HTTPException(status_code=403, detail=reason or "API key updates are disabled.")

    if requires_token:
        provided = request.headers.get("x-admin-token") or ""
        if not verify_admin_token(provided, settings.api_keys_admin_token):
            raise HTTPException(
                status_code=401,
                detail="Valid X-Admin-Token header is required to modify API keys.",
            )


@router.get("/api/keys", response_model=ApiKeysStatusResponse)
@limiter.limit("30/minute")
def get_api_keys_status(request: Request, response: Response):
    """Return masked API key status, fallback readiness, and keyless built-in service inventory."""
    _apply_no_store(response)
    writable, reason, requires_token = _write_policy_for_request(request)
    return get_keys_status_snapshot(
        writable=writable,
        write_block_reason=reason,
        requires_admin_token=requires_token,
    )


@router.put("/api/keys", response_model=UpdateApiKeysResponse)
@limiter.limit("10/minute")
def update_api_keys(request: Request, response: Response, body: UpdateApiKeysRequest):
    """Validate and atomically save API keys/project IDs to backend/.env and reload settings."""
    _apply_no_store(response)
    _enforce_mutating_guards(request)

    updates = body.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No API key fields were provided.")

    try:
        outcome = update_managed_keys(updates)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    writable, reason, requires_token = _write_policy_for_request(request)
    snapshot = get_keys_status_snapshot(
        writable=writable,
        write_block_reason=reason,
        requires_admin_token=requires_token,
    )
    persisted = outcome["persisted_to_env"]
    updated_count = len(outcome["updated_keys"])
    msg = (
        f"Saved {updated_count} setting(s) to backend/.env and reloaded live runtime."
        if persisted
        else f"Applied {updated_count} setting(s) to live runtime (.env file could not be written on disk)."
    )
    return {
        "updated_keys": outcome["updated_keys"],
        "persisted_to_env": persisted,
        "message": msg,
        "status": snapshot,
    }


@router.post("/api/keys/verify", response_model=VerifyApiKeysResponse)
@limiter.limit("6/minute")
async def verify_api_keys(request: Request, response: Response):
    """Run non-destructive live connectivity checks for configured primary & fallback credentials."""
    _apply_no_store(response)
    _enforce_mutating_guards(request)

    settings = get_settings()
    results: list[dict[str, str]] = []

    for field_id, env_var, raw_key in (
        ("gemini_api_key", "GEMINI_API_KEY", settings.gemini_api_key),
        ("gemini_fallback_api_key", "GEMINI_FALLBACK_API_KEY", settings.gemini_fallback_api_key),
    ):
        clean_key = (raw_key or "").strip()
        if not clean_key:
            results.append(
                {
                    "id": field_id,
                    "env_var": env_var,
                    "status": "unconfigured",
                    "message": "Not configured.",
                }
            )
        else:
            ok, msg = await asyncio.to_thread(verify_gemini_key, clean_key, settings.gemini_model)
            results.append(
                {
                    "id": field_id,
                    "env_var": env_var,
                    "status": "valid" if ok else "invalid",
                    "message": msg,
                }
            )

    gee_checked = False
    for field_id, env_var, raw_proj in (
        ("gee_project", "GEE_PROJECT", settings.gee_project),
        ("gee_fallback_project", "GEE_FALLBACK_PROJECT", settings.gee_fallback_project),
    ):
        clean_proj = (raw_proj or "").strip()
        if not clean_proj:
            results.append(
                {
                    "id": field_id,
                    "env_var": env_var,
                    "status": "unconfigured",
                    "message": "Not configured.",
                }
            )
        else:
            gee_checked = True
            ok, msg = await asyncio.to_thread(verify_gee_project, clean_proj)
            results.append(
                {
                    "id": field_id,
                    "env_var": env_var,
                    "status": "valid" if ok else "invalid",
                    "message": msg,
                }
            )

    if gee_checked:
        reset_initialized_gee_project()
        reset_gee_circuit_breaker()

    writable, reason, requires_token = _write_policy_for_request(request)
    snapshot = get_keys_status_snapshot(
        writable=writable,
        write_block_reason=reason,
        requires_admin_token=requires_token,
    )
    return {
        "results": results,
        "summary": snapshot["summary"],
    }
