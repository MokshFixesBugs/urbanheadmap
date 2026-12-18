"""Centralized secret masking, log redaction, validation scrubbing, and local/origin access guards."""
from __future__ import annotations

import hmac
import ipaddress
import re
from typing import Any, Optional

from fastapi import Request

from app.config import get_settings
from app.request_keys import get_request_secret_values

_KEY_PARAM_RE = re.compile(r"([?&](?:api_?key|key)=)[^&\s'\"]+", re.IGNORECASE)
_GOOGLE_API_KEY_RE = re.compile(r"AIza[0-9A-Za-z_-]{20,}")
_SENSITIVE_LOC_TOKENS = ("key", "token", "secret", "project", "password")
_LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}


def mask_secret(value: str) -> Optional[str]:
    """Return an irreversible masked preview (e.g. ••••••••1234), or None if empty."""
    clean = (value or "").strip()
    if not clean:
        return None
    if len(clean) < 8:
        return "••••••••"
    return f"••••••••{clean[-4:]}"


def redact_secrets(message: Any, *extra_secrets: str) -> str:
    """Scrub configured credentials, URL key params, and API key patterns from text."""
    text = str(message)
    secrets: list[str] = [s.strip() for s in extra_secrets if isinstance(s, str) and s.strip()]

    try:
        settings = get_settings()
        for candidate in (
            settings.gemini_api_key,
            settings.gemini_fallback_api_key,
            settings.gee_project,
            settings.gee_fallback_project,
            settings.gee_credentials_json,
            settings.api_keys_admin_token,
        ):
            clean = (candidate or "").strip()
            if clean:
                secrets.append(clean)
        secrets.extend(get_request_secret_values())
    except Exception:
        pass

    for secret in sorted(set(secrets), key=len, reverse=True):
        text = text.replace(secret, "[REDACTED]")

    text = _KEY_PARAM_RE.sub(r"\1[REDACTED]", text)
    text = _GOOGLE_API_KEY_RE.sub("[REDACTED]", text)
    return text


def scrub_validation_errors(errors: list[dict[str, Any]], *, scrub_all: bool = False) -> list[dict[str, Any]]:
    """Strip raw input values from 422 Pydantic validation errors for sensitive endpoints/fields."""
    cleaned: list[dict[str, Any]] = []
    for err in errors:
        entry = dict(err)
        loc_parts = [str(p).lower() for p in (entry.get("loc") or ())]
        is_sensitive_field = scrub_all or any(
            tok in part for part in loc_parts for tok in _SENSITIVE_LOC_TOKENS
        )
        if is_sensitive_field and "input" in entry:
            entry["input"] = "[REDACTED]"
        cleaned.append(entry)
    return cleaned


def _extract_host_without_port(host_header: str) -> str:
    raw = (host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end != -1 else raw
    if ":" in raw:
        return raw.split(":", 1)[0]
    return raw


_DOCKER_BRIDGE_NET = ipaddress.ip_network("172.16.0.0/12")


def is_local_request(request: Request) -> bool:
    """Return True only when the caller originates from loopback (or local Docker proxy)."""
    hostname = _extract_host_without_port(request.headers.get("host", ""))
    local_host_header = hostname in _LOCAL_HOSTNAMES

    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        for hop in xff.split(","):
            hop_ip = hop.strip()
            if not hop_ip:
                continue
            try:
                parsed_hop = ipaddress.ip_address(hop_ip)
            except ValueError:
                return False
            if parsed_hop.is_loopback:
                continue
            if local_host_header and parsed_hop in _DOCKER_BRIDGE_NET:
                continue
            return False

    client_host = (request.client.host if request.client else "") or ""
    if client_host == "testclient":
        return True

    try:
        ip = ipaddress.ip_address(client_host)
    except ValueError:
        return False

    if ip.is_loopback:
        return True

    # Support local Docker bridge forwarding only when Host resolves to localhost
    if ip in _DOCKER_BRIDGE_NET:
        return local_host_header

    return False


def is_allowed_origin(request: Request, allowed_origins: list[str]) -> bool:
    """Validate browser Origin header against configured CORS origins or same-origin Host."""
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        return True

    normalized_allowed = {o.strip().rstrip("/") for o in allowed_origins if o.strip()}
    if origin in normalized_allowed:
        return True

    host = (request.headers.get("host") or "").strip()
    if host:
        same_origin = f"{request.url.scheme}://{host}".rstrip("/")
        if origin == same_origin:
            return True

    return False


def verify_admin_token(provided: str, expected: str) -> bool:
    """Constant-time verification of X-Admin-Token against API_KEYS_ADMIN_TOKEN."""
    prov = (provided or "").strip()
    exp = (expected or "").strip()
    if not prov or not exp:
        return False
    return hmac.compare_digest(prov.encode("utf-8"), exp.encode("utf-8"))
