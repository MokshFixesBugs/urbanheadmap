"""Request-scoped BYOK (Bring Your Own Key) header extraction and ContextVar management."""
from __future__ import annotations

import base64
from contextvars import ContextVar, Token
from dataclasses import dataclass
import json
import re
from typing import Mapping, Optional

from app.config import (
    DEFAULT_GEMINI_FALLBACK_MODEL,
    DEFAULT_GEMINI_MODEL,
    get_settings,
)

HEADER_GEMINI_KEY = "x-uhi-gemini-key"
HEADER_GEMINI_FALLBACK_KEY = "x-uhi-gemini-fallback-key"
HEADER_GEMINI_MODEL = "x-uhi-gemini-model"
HEADER_GEMINI_FALLBACK_MODEL = "x-uhi-gemini-fallback-model"
HEADER_GEE_PROJECT = "x-uhi-gee-project"
HEADER_GEE_FALLBACK_PROJECT = "x-uhi-gee-fallback-project"
HEADER_GEE_CREDENTIALS = "x-uhi-gee-credentials"

_CONTROL_CHARS_RE = re.compile(r"[\r\n\x00-\x1f\x7f]")
_API_KEY_RE = re.compile(r"^[A-Za-z0-9._:+/@~=-]{8,256}$")
_GEE_PROJECT_RE = re.compile(r"^[a-zA-Z0-9._:-]{3,128}$")
_MODEL_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$")
_MAX_GEE_CREDS_BYTES = 16_384


@dataclass(frozen=True)
class RequestKeyOverrides:
    """Validated per-request user credentials supplied by the caller's browser."""

    gemini_api_key: str = ""
    gemini_fallback_api_key: str = ""
    gemini_model: str = ""
    gemini_fallback_model: str = ""
    gee_project: str = ""
    gee_fallback_project: str = ""
    gee_credentials_json: str = ""

    def has_gemini(self) -> bool:
        return bool(
            self.gemini_api_key
            or self.gemini_fallback_api_key
            or self.gemini_model
            or self.gemini_fallback_model
        )

    def has_gee(self) -> bool:
        return bool(
            self.gee_project
            or self.gee_fallback_project
            or self.gee_credentials_json
        )

    def has_any(self) -> bool:
        return self.has_gemini() or self.has_gee()


_request_keys_var: ContextVar[Optional[RequestKeyOverrides]] = ContextVar(
    "uhi_request_key_overrides",
    default=None,
)


def _clean_match(raw: Optional[str], pattern: re.Pattern[str]) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    if _CONTROL_CHARS_RE.search(raw):
        return ""
    clean = raw.strip()
    if not clean or not pattern.fullmatch(clean):
        return ""
    return clean


def decode_gee_credentials_header(raw: Optional[str]) -> str:
    """Decode and validate a base64-encoded (or compact JSON) GEE credentials header."""
    if not raw or not isinstance(raw, str):
        return ""
    clean = raw.strip()
    if not clean or len(clean) > _MAX_GEE_CREDS_BYTES * 2:
        return ""

    text = ""
    if clean.startswith("{"):
        text = clean
    else:
        try:
            padded = clean + "=" * (-len(clean) % 4)
            decoded = base64.b64decode(padded.encode("ascii"), validate=True)
            if len(decoded) > _MAX_GEE_CREDS_BYTES:
                return ""
            text = decoded.decode("utf-8")
        except Exception:
            return ""

    if len(text.encode("utf-8")) > _MAX_GEE_CREDS_BYTES:
        return ""

    try:
        parsed = json.loads(text)
    except Exception:
        return ""

    if not isinstance(parsed, dict):
        return ""

    is_service_account = (
        parsed.get("type") == "service_account"
        and bool(parsed.get("client_email"))
        and bool(parsed.get("private_key"))
    )
    is_oauth_creds = bool(parsed.get("refresh_token"))
    if not (is_service_account or is_oauth_creds):
        return ""

    return json.dumps(parsed, separators=(",", ":"))


def extract_request_key_overrides(headers: Mapping[str, str]) -> Optional[RequestKeyOverrides]:
    """Extract validated BYOK overrides from incoming HTTP headers."""
    lowered = {k.lower(): v for k, v in headers.items()}
    overrides = RequestKeyOverrides(
        gemini_api_key=_clean_match(lowered.get(HEADER_GEMINI_KEY), _API_KEY_RE),
        gemini_fallback_api_key=_clean_match(lowered.get(HEADER_GEMINI_FALLBACK_KEY), _API_KEY_RE),
        gemini_model=_clean_match(lowered.get(HEADER_GEMINI_MODEL), _MODEL_NAME_RE),
        gemini_fallback_model=_clean_match(lowered.get(HEADER_GEMINI_FALLBACK_MODEL), _MODEL_NAME_RE),
        gee_project=_clean_match(lowered.get(HEADER_GEE_PROJECT), _GEE_PROJECT_RE),
        gee_fallback_project=_clean_match(lowered.get(HEADER_GEE_FALLBACK_PROJECT), _GEE_PROJECT_RE),
        gee_credentials_json=decode_gee_credentials_header(lowered.get(HEADER_GEE_CREDENTIALS)),
    )
    return overrides if overrides.has_any() else None


def set_request_key_overrides(overrides: Optional[RequestKeyOverrides]) -> Token:
    return _request_keys_var.set(overrides)


def reset_request_key_overrides(token: Token) -> None:
    _request_keys_var.reset(token)


def get_request_key_overrides() -> Optional[RequestKeyOverrides]:
    return _request_keys_var.get()


def has_request_gemini_overrides() -> bool:
    ov = _request_keys_var.get()
    return bool(ov and ov.has_gemini())


def has_request_gee_overrides() -> bool:
    ov = _request_keys_var.get()
    return bool(ov and ov.has_gee())


def get_effective_gemini_keys() -> list[tuple[str, str]]:
    """Return ordered (slot, api_key) pairs prioritizing request browser overrides over server env."""
    settings = get_settings()
    ov = _request_keys_var.get()
    primary = (ov.gemini_api_key if ov and ov.gemini_api_key else settings.gemini_api_key or "").strip()
    fallback = (
        ov.gemini_fallback_api_key
        if ov and ov.gemini_fallback_api_key
        else settings.gemini_fallback_api_key or ""
    ).strip()

    candidates: list[tuple[str, str]] = []
    if primary:
        candidates.append(("primary", primary))
    if fallback and fallback != primary:
        candidates.append(("fallback", fallback))
    return candidates


def get_effective_gemini_models() -> tuple[str, str]:
    """Return (primary_model, fallback_model) prioritizing request browser overrides."""
    settings = get_settings()
    ov = _request_keys_var.get()
    primary = (
        ov.gemini_model
        if ov and ov.gemini_model
        else (settings.gemini_model or DEFAULT_GEMINI_MODEL)
    ).strip() or DEFAULT_GEMINI_MODEL
    fallback = (
        ov.gemini_fallback_model
        if ov and ov.gemini_fallback_model
        else (settings.gemini_fallback_model or DEFAULT_GEMINI_FALLBACK_MODEL)
    ).strip() or DEFAULT_GEMINI_FALLBACK_MODEL
    return primary, fallback


def get_effective_gee_projects() -> list[tuple[str, str]]:
    """Return ordered (slot, project_id) pairs prioritizing request browser overrides over server env."""
    settings = get_settings()
    ov = _request_keys_var.get()
    primary = (ov.gee_project if ov and ov.gee_project else settings.gee_project or "").strip()
    fallback = (
        ov.gee_fallback_project
        if ov and ov.gee_fallback_project
        else settings.gee_fallback_project or ""
    ).strip()

    candidates: list[tuple[str, str]] = []
    if primary:
        candidates.append(("primary", primary))
    if fallback and fallback != primary:
        candidates.append(("fallback", fallback))
    return candidates


def get_effective_gee_credentials_json() -> str:
    """Return GEE credentials JSON prioritizing request browser override over server env."""
    settings = get_settings()
    ov = _request_keys_var.get()
    if ov and ov.gee_credentials_json:
        return ov.gee_credentials_json
    return (settings.gee_credentials_json or "").strip()


def get_request_secret_values() -> list[str]:
    """Return sensitive strings from active request overrides for mandatory log/error redaction."""
    ov = _request_keys_var.get()
    if not ov:
        return []
    secrets: list[str] = []
    for val in (
        ov.gemini_api_key,
        ov.gemini_fallback_api_key,
        ov.gee_project,
        ov.gee_fallback_project,
        ov.gee_credentials_json,
    ):
        if val:
            secrets.append(val)
    if ov.gee_credentials_json:
        try:
            parsed = json.loads(ov.gee_credentials_json)
            if isinstance(parsed, dict):
                for key in ("private_key", "refresh_token", "client_secret", "private_key_id"):
                    v = parsed.get(key)
                    if isinstance(v, str) and v.strip():
                        secrets.append(v.strip())
        except Exception:
            pass
    return secrets
