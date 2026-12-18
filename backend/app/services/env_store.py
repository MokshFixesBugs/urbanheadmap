"""Thread-safe allowlisted .env persistence, validation, and live runtime reload for API keys."""
from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from pathlib import Path
import re
import tempfile
import threading
from typing import Any, Optional

from dotenv import dotenv_values

from app.cache import get_cache
from app.config import (
    DEFAULT_GEMINI_FALLBACK_MODEL,
    DEFAULT_GEMINI_MODEL,
    RECOMMENDED_GEMINI_MODELS,
    get_env_file_path,
    get_settings,
)
from app.request_keys import (
    get_effective_gemini_keys,
    get_effective_gemini_models,
    get_effective_gee_credentials_json,
    get_effective_gee_projects,
    get_request_key_overrides,
    has_request_gemini_overrides,
)
from app.services.gemini_service import get_gemini_runtime_status, reset_gemini_runtime_status
from app.services.satellite.factory import get_gee_status, reset_gee_circuit_breaker
from app.services.satellite.gee_provider import reset_initialized_gee_project
from app.services.security import mask_secret

logger = logging.getLogger("uhi.env_store")

_env_lock = threading.Lock()
_ENV_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_CONTROL_CHARS_RE = re.compile(r"[\r\n\x00-\x1f\x7f]")
_API_KEY_RE = re.compile(r"^[A-Za-z0-9._:+/@~=-]{8,256}$")
_GEE_PROJECT_RE = re.compile(r"^[a-zA-Z0-9._:-]{3,128}$")
_MODEL_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$")


@dataclass(frozen=True)
class KeySlotSpec:
    id: str
    env_var: str
    service: str
    role: str
    label: str
    description: str
    required: bool
    secret: bool
    masked: bool
    used_by: tuple[str, ...]
    docs_url: Optional[str] = None
    docs_label: Optional[str] = None
    guide_url: Optional[str] = None
    default_value: str = ""


KEY_SPECS: tuple[KeySlotSpec, ...] = (
    KeySlotSpec(
        id="gemini_api_key",
        env_var="GEMINI_API_KEY",
        service="gemini",
        role="primary",
        label="Primary Gemini API Key",
        description="Powers AI cooling advisories and narrative PDF summaries. Falls back to the fallback key or deterministic rule engine if unset or failing.",
        required=False,
        secret=True,
        masked=True,
        used_by=("/api/suggest", "/api/export/pdf"),
        docs_url="https://aistudio.google.com/apikey",
        docs_label="Google AI Studio",
        guide_url="https://ai.google.dev/gemini-api/docs/api-key",
    ),
    KeySlotSpec(
        id="gemini_fallback_api_key",
        env_var="GEMINI_FALLBACK_API_KEY",
        service="gemini",
        role="fallback",
        label="Fallback Gemini API Key",
        description="Backup Gemini key used automatically if the primary key hits quota limits, expires, or fails authentication.",
        required=False,
        secret=True,
        masked=True,
        used_by=("/api/suggest", "/api/export/pdf"),
        docs_url="https://aistudio.google.com/apikey",
        docs_label="Create Backup Key",
        guide_url="https://ai.google.dev/gemini-api/docs/api-key",
    ),
    KeySlotSpec(
        id="gemini_model",
        env_var="GEMINI_MODEL",
        service="gemini",
        role="model_primary",
        label="Primary Gemini Model",
        description="First Gemini model tried for AI cooling advisories.",
        required=False,
        secret=False,
        masked=False,
        used_by=("/api/suggest", "/api/export/pdf"),
        docs_url="https://ai.google.dev/gemini-api/docs/models",
        docs_label="Model Catalog",
        default_value=DEFAULT_GEMINI_MODEL,
    ),
    KeySlotSpec(
        id="gemini_fallback_model",
        env_var="GEMINI_FALLBACK_MODEL",
        service="gemini",
        role="model_fallback",
        label="Fallback Gemini Model",
        description="Backup Gemini model tried automatically if the primary model fails or is throttled.",
        required=False,
        secret=False,
        masked=False,
        used_by=("/api/suggest", "/api/export/pdf"),
        docs_url="https://ai.google.dev/gemini-api/docs/models",
        docs_label="Model Catalog",
        default_value=DEFAULT_GEMINI_FALLBACK_MODEL,
    ),
    KeySlotSpec(
        id="gee_project",
        env_var="GEE_PROJECT",
        service="gee",
        role="primary",
        label="Primary Google Earth Engine Project ID",
        description="Google Cloud Project ID for live Landsat 8+9, ESA WorldCover, MODIS, and GHSL satellite telemetry (requires local earthengine authenticate).",
        required=False,
        secret=False,
        masked=True,
        used_by=("/api/analyze", "/api/analyze/stream", "/api/trend", "/api/seasonal", "/api/inspect"),
        docs_url="https://console.cloud.google.com/earth-engine/configuration",
        docs_label="Register GEE Project",
        guide_url="https://developers.google.com/earth-engine/guides/access",
    ),
    KeySlotSpec(
        id="gee_fallback_project",
        env_var="GEE_FALLBACK_PROJECT",
        service="gee",
        role="fallback",
        label="Fallback Google Earth Engine Project ID",
        description="Backup Google Cloud Project ID tried automatically if the primary GEE project fails initialization or quota.",
        required=False,
        secret=False,
        masked=True,
        used_by=("/api/analyze", "/api/analyze/stream", "/api/trend", "/api/seasonal", "/api/inspect"),
        docs_url="https://console.cloud.google.com/earth-engine/configuration",
        docs_label="Add Backup Project",
        guide_url="https://developers.google.com/earth-engine/guides/access",
    ),
)

_SPECS_BY_ID: dict[str, KeySlotSpec] = {s.id: s for s in KEY_SPECS}

PROVIDER_LINKS: dict[str, list[dict[str, str]]] = {
    "gemini": [
        {
            "label": "Get Gemini API Key",
            "url": "https://aistudio.google.com/apikey",
            "kind": "console",
            "description": "Create primary & fallback keys in Google AI Studio",
        },
        {
            "label": "API Key Guide",
            "url": "https://ai.google.dev/gemini-api/docs/api-key",
            "kind": "docs",
            "description": "Official Gemini API key setup & billing limits",
        },
        {
            "label": "Model Catalog",
            "url": "https://ai.google.dev/gemini-api/docs/models",
            "kind": "docs",
            "description": "Browse available Gemini model IDs",
        },
    ],
    "gee": [
        {
            "label": "Register GEE Project",
            "url": "https://console.cloud.google.com/earth-engine/configuration",
            "kind": "console",
            "description": "Create or register a Google Cloud Project for Earth Engine",
        },
        {
            "label": "Setup Guide",
            "url": "https://developers.google.com/earth-engine/guides/access",
            "kind": "docs",
            "description": "Non-commercial & commercial Earth Engine registration steps",
        },
        {
            "label": "Auth CLI Docs",
            "url": "https://developers.google.com/earth-engine/guides/auth",
            "kind": "docs",
            "description": "Authenticate local host via earthengine authenticate",
        },
    ],
}

KEYLESS_SERVICES: tuple[dict[str, Any], ...] = (
    {
        "id": "open_meteo",
        "name": "Open-Meteo Weather",
        "provider": "api.open-meteo.com",
        "purpose": "Live 2m ambient temperature, NOAA Heat Index & 7-day forecast",
        "requires_key": False,
        "docs_url": "https://open-meteo.com/en/docs",
    },
    {
        "id": "osm_nominatim",
        "name": "OSM Nominatim Geocoding",
        "provider": "nominatim.openstreetmap.org",
        "purpose": "Worldwide city search autocomplete & hotspot reverse geocoding",
        "requires_key": False,
        "docs_url": "https://nominatim.org/release-docs/latest/api/Overview/",
    },
    {
        "id": "basemap_tiles",
        "name": "Esri ArcGIS & OSM Basemaps",
        "provider": "Esri / OpenStreetMap",
        "purpose": "Interactive dark/satellite/street map layers & PDF overview map",
        "requires_key": False,
        "docs_url": "https://operations.osmfoundation.org/policies/tiles/",
    },
)


def _validate_field_value(spec: KeySlotSpec, raw_val: str) -> str:
    """Validate and normalize an allowlisted field value without echoing secrets in errors."""
    if not isinstance(raw_val, str):
        raise ValueError(f"{spec.env_var} must be a string.")
    if _CONTROL_CHARS_RE.search(raw_val):
        raise ValueError(f"{spec.env_var} contains invalid control or newline characters.")

    clean = raw_val.strip()
    if spec.role in ("model_primary", "model_fallback"):
        if not clean:
            return spec.default_value
        if not _MODEL_NAME_RE.fullmatch(clean):
            raise ValueError(
                f"{spec.env_var} must be 2–64 characters using letters, digits, '.', '_', or '-'."
            )
        return clean

    if not clean:
        return ""

    if spec.service == "gemini":
        if not _API_KEY_RE.fullmatch(clean):
            raise ValueError(
                f"{spec.env_var} must be 8–256 non-whitespace printable key characters."
            )
        return clean

    if spec.service == "gee":
        if not _GEE_PROJECT_RE.fullmatch(clean):
            raise ValueError(
                f"{spec.env_var} must be 3–128 characters using letters, digits, '.', '_', ':', or '-'."
            )
        return clean

    raise ValueError(f"Unsupported key field: {spec.id}")


def _render_updated_env(existing_text: str, env_updates: dict[str, str]) -> str:
    """Update or append managed keys while preserving comments, blank lines, and unrelated vars."""
    lines = existing_text.splitlines() if existing_text else []
    rendered: list[str] = []
    seen_vars: set[str] = set()

    for line in lines:
        match = _ENV_LINE_RE.match(line)
        if match:
            var_name = match.group(1)
            if var_name in env_updates:
                if var_name not in seen_vars:
                    rendered.append(f"{var_name}={env_updates[var_name]}")
                    seen_vars.add(var_name)
                continue
        rendered.append(line)

    for var_name, val in env_updates.items():
        if var_name not in seen_vars:
            rendered.append(f"{var_name}={val}")
            seen_vars.add(var_name)

    return ("\n".join(rendered) + "\n") if rendered else ""


def _write_env_atomic(env_path: Path, content: str) -> bool:
    """Atomically persist .env content to disk; returns False if filesystem is read-only."""
    tmp_path: Optional[Path] = None
    try:
        env_path.parent.mkdir(parents=True, exist_ok=True)
        fd, raw_tmp = tempfile.mkstemp(prefix=".env.tmp.", dir=str(env_path.parent))
        tmp_path = Path(raw_tmp)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
                fh.flush()
                os.fsync(fh.fileno())
            if os.name != "nt":
                os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, env_path)
            tmp_path = None
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        return True
    except OSError as exc:
        logger.warning("Could not persist .env file at %s (%s); applying runtime update only", env_path, exc)
        return False


def update_managed_keys(updates: dict[str, str]) -> dict[str, Any]:
    """Validate, atomically persist to backend/.env, sync runtime env, and clear dependent caches."""
    if not updates:
        return {"updated_keys": [], "persisted_to_env": True}

    validated_by_id: dict[str, str] = {}
    env_updates: dict[str, str] = {}
    changed_services: set[str] = set()

    for field_id, raw_val in updates.items():
        spec = _SPECS_BY_ID.get(field_id)
        if spec is None:
            raise ValueError(f"Field '{field_id}' is not an allowlisted API key configuration field.")
        normalized = _validate_field_value(spec, raw_val)
        validated_by_id[field_id] = normalized
        env_updates[spec.env_var] = normalized
        changed_services.add(spec.service)

    with _env_lock:
        env_path = get_env_file_path()
        existing_text = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
        new_text = _render_updated_env(existing_text, env_updates)
        persisted = _write_env_atomic(env_path, new_text)

        for var_name, val in env_updates.items():
            if val:
                os.environ[var_name] = val
            elif persisted:
                os.environ.pop(var_name, None)
            else:
                os.environ[var_name] = ""

        get_settings.cache_clear()

    if "gemini" in changed_services:
        reset_gemini_runtime_status()
        cache = get_cache()
        cache.clear_namespace("advisory")
        cache.clear_namespace("advisory_custom")

    if "gee" in changed_services:
        reset_initialized_gee_project()
        reset_gee_circuit_breaker()
        get_cache().clear_namespace("gee_tiles")

    return {
        "updated_keys": list(env_updates.keys()),
        "persisted_to_env": persisted,
    }


_GEE_CREDENTIALS_BROWSER_SPEC = KeySlotSpec(
    id="gee_credentials_json",
    env_var="GEE_CREDENTIALS_JSON",
    service="gee",
    role="credentials",
    label="Google Earth Engine Credentials JSON (Optional)",
    description="GCP Service Account JSON or Earth Engine OAuth JSON (~/.config/earthengine/credentials). Stored in your browser only and sent over HTTPS for live Landsat/MODIS/WorldCover telemetry.",
    required=False,
    secret=True,
    masked=True,
    used_by=("/api/analyze", "/api/analyze/stream", "/api/trend", "/api/seasonal", "/api/inspect"),
    docs_url="https://developers.google.com/earth-engine/guides/service_account",
    docs_label="Service Account Docs",
    guide_url="https://developers.google.com/earth-engine/guides/auth",
)


def _mask_credentials_preview(raw_json: str) -> Optional[str]:
    clean = (raw_json or "").strip()
    if not clean:
        return None
    try:
        import json as _json
        parsed = _json.loads(clean)
        if isinstance(parsed, dict):
            if parsed.get("type") == "service_account" and parsed.get("client_email"):
                local = str(parsed["client_email"]).split("@", 1)[0]
                tail = local[-4:] if len(local) >= 4 else local
                return f"SA ••••{tail}"
            if parsed.get("refresh_token"):
                return "OAuth ••••JSON"
    except Exception:
        pass
    return mask_secret(clean)


def get_keys_status_snapshot(
    *,
    writable: bool,
    write_block_reason: Optional[str],
    requires_admin_token: bool,
) -> dict[str, Any]:
    """Build masked status snapshot of all managed API keys, models, and keyless services."""
    settings = get_settings()
    env_path = get_env_file_path()
    env_file_present = env_path.exists()
    file_values = dotenv_values(env_path) if env_file_present else {}
    overrides = get_request_key_overrides()

    active_specs: list[KeySlotSpec] = list(KEY_SPECS)
    if settings.browser_keys_enabled:
        active_specs.append(_GEE_CREDENTIALS_BROWSER_SPEC)

    slots: list[dict[str, Any]] = []
    for spec in active_specs:
        browser_val = (getattr(overrides, spec.id, "") or "").strip() if overrides else ""
        server_val = (getattr(settings, spec.id, "") or "").strip()
        raw_val = browser_val or server_val
        if not raw_val and spec.default_value:
            raw_val = spec.default_value

        file_val = (file_values.get(spec.env_var) or "").strip()
        if browser_val:
            source = "browser"
        elif not raw_val:
            source = "unset"
        elif file_val == raw_val:
            source = "env_file"
        else:
            source = "environment"

        if spec.id == "gee_credentials_json":
            preview = _mask_credentials_preview(raw_val) if raw_val else None
        else:
            preview = mask_secret(raw_val) if spec.masked else None

        slots.append(
            {
                "id": spec.id,
                "env_var": spec.env_var,
                "service": spec.service,
                "role": spec.role,
                "label": spec.label,
                "description": spec.description,
                "required": spec.required,
                "secret": spec.secret,
                "configured": bool(raw_val),
                "masked_preview": preview,
                "value": None if spec.masked else raw_val,
                "source": source,
                "used_by": list(spec.used_by),
                "docs_url": spec.docs_url,
                "docs_label": spec.docs_label,
                "guide_url": spec.guide_url,
            }
        )

    gee = get_gee_status()
    gemini_rt = get_gemini_runtime_status()
    effective_gemini = dict(get_effective_gemini_keys())
    primary_model, fallback_model = get_effective_gemini_models()
    effective_gee = dict(get_effective_gee_projects())
    gemini_primary = "primary" in effective_gemini
    gemini_fallback = "fallback" in effective_gemini
    gee_primary = "primary" in effective_gee
    gee_fallback = "fallback" in effective_gee
    # Ensure credentials JSON presence is accounted for cleanly
    _ = get_effective_gee_credentials_json()

    return {
        "writable": writable,
        "write_block_reason": write_block_reason,
        "requires_admin_token": requires_admin_token,
        "env_file_present": env_file_present,
        "browser_keys_enabled": bool(settings.browser_keys_enabled),
        "recommended_gemini_models": list(RECOMMENDED_GEMINI_MODELS),
        "keys": slots,
        "keyless_services": [dict(item) for item in KEYLESS_SERVICES],
        "provider_links": {
            k: [dict(link) for link in v]
            for k, v in PROVIDER_LINKS.items()
        },
        "summary": {
            "gemini_configured": gemini_primary or gemini_fallback,
            "gemini_primary_configured": gemini_primary,
            "gemini_fallback_configured": gemini_fallback,
            "gemini_active_slot": None if has_request_gemini_overrides() else gemini_rt.get("active_slot"),
            "gemini_model": primary_model,
            "gemini_fallback_model": fallback_model,
            "gee_configured": gee["gee_configured"],
            "gee_primary_configured": gee_primary,
            "gee_fallback_configured": gee_fallback,
            "gee_ready": gee["gee_ready"],
            "gee_data_mode": gee["data_mode"],
            "gee_active_slot": gee.get("gee_active_slot"),
            "gee_error": gee["gee_error"],
        },
    }
