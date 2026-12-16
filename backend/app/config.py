"""Application settings and configuration loaded from backend/.env."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed runtime configuration for the UHI Detector backend."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gee_project: str = ""
    data_mode: Literal["auto", "gee", "fallback"] = "auto"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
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

    def resolved_cache_path(self) -> Path:
        p = Path(self.cache_db_path)
        if not p.is_absolute():
            p = BACKEND_DIR / p
        return p


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()
