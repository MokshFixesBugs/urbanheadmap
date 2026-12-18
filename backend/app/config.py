"""Application settings and configuration loaded from backend/.env."""
from functools import lru_cache
import os
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
DEFAULT_GEMINI_FALLBACK_MODEL = "gemini-3.5-flash-lite"
RECOMMENDED_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-pro",
)


def get_env_file_path() -> Path:
    """Resolve the active .env path, honoring optional ENV_FILE_PATH overrides for tests."""
    override = os.environ.get("ENV_FILE_PATH", "").strip()
    if override:
        return Path(override)
    return BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Typed runtime configuration for the UHI Detector backend."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gee_project: str = ""
    gee_fallback_project: str = ""
    gee_credentials_json: str = ""
    data_mode: Literal["auto", "gee", "fallback"] = "auto"
    gemini_api_key: str = ""
    gemini_fallback_api_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_fallback_model: str = DEFAULT_GEMINI_FALLBACK_MODEL
    api_keys_ui_enabled: bool = True
    api_keys_admin_token: str = ""
    api_keys_allow_remote: bool = False
    browser_keys_enabled: bool = False
    frontend_dist_dir: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    cache_db_path: str = "data/uhi_cache.db"
    cache_max_entries: int = 5_000
    log_level: str = "INFO"
    rate_limit_enabled: bool = True

    # Cache TTLs (seconds)
    satellite_ttl_s: int = 86_400      # 24 hours
    gee_tile_ttl_s: int = 1_800        # 30 minutes for ephemeral GEE getMapId URLs
    trend_ttl_s: int = 604_800         # 7 days
    seasonal_ttl_s: int = 604_800      # 7 days
    weather_ttl_s: int = 1_800         # 30 minutes
    geocode_ttl_s: int = 2_592_000     # 30 days
    advisory_ttl_s: int = 86_400       # 24 hours

    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["http://localhost:5173"]

    def gemini_api_keys(self) -> list[tuple[str, str]]:
        """Ordered, deduplicated (slot, api_key) candidates for Gemini failover."""
        candidates: list[tuple[str, str]] = []
        primary = (self.gemini_api_key or "").strip()
        fallback = (self.gemini_fallback_api_key or "").strip()
        if primary:
            candidates.append(("primary", primary))
        if fallback and fallback != primary:
            candidates.append(("fallback", fallback))
        return candidates

    def gee_projects(self) -> list[tuple[str, str]]:
        """Ordered, deduplicated (slot, project_id) candidates for GEE failover."""
        candidates: list[tuple[str, str]] = []
        primary = (self.gee_project or "").strip()
        fallback = (self.gee_fallback_project or "").strip()
        if primary:
            candidates.append(("primary", primary))
        if fallback and fallback != primary:
            candidates.append(("fallback", fallback))
        return candidates

    def resolved_cache_path(self) -> Path:
        p = Path(self.cache_db_path)
        if not p.is_absolute():
            p = BACKEND_DIR / p
        return p

    def resolved_frontend_dist_path(self) -> Path | None:
        raw = (self.frontend_dist_dir or "").strip()
        if not raw:
            return None
        p = Path(raw)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        return p


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings(_env_file=str(get_env_file_path()))
