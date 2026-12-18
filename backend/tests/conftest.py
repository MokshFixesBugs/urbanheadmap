"""Shared pytest fixtures: isolated temp SQLite cache, fallback mode, FastAPI TestClient."""
from __future__ import annotations

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.cache import reset_cache_for_tests
from app.config import DEFAULT_GEMINI_FALLBACK_MODEL, DEFAULT_GEMINI_MODEL, get_settings
from app.services.gemini_service import reset_gemini_runtime_status
from app.services.satellite.factory import reset_gee_circuit_breaker
from app.services.satellite.gee_provider import reset_initialized_gee_project


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch):
    """Isolate cache DB, temp .env file, force fallback_demo mode, and reset runtime state."""
    db_path = tmp_path / "test_uhi.db"
    env_path = tmp_path / ".env"
    monkeypatch.setenv("ENV_FILE_PATH", str(env_path))
    monkeypatch.setenv("DATA_MODE", "fallback")
    monkeypatch.setenv("GEE_PROJECT", "")
    monkeypatch.setenv("GEE_FALLBACK_PROJECT", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_FALLBACK_API_KEY", "")
    monkeypatch.setenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", DEFAULT_GEMINI_FALLBACK_MODEL)
    monkeypatch.setenv("API_KEYS_UI_ENABLED", "true")
    monkeypatch.setenv("API_KEYS_ADMIN_TOKEN", "")
    monkeypatch.setenv("API_KEYS_ALLOW_REMOTE", "false")
    monkeypatch.setenv("BROWSER_KEYS_ENABLED", "false")
    monkeypatch.setenv("GEE_CREDENTIALS_JSON", "")
    monkeypatch.setenv("FRONTEND_DIST_DIR", "")
    monkeypatch.setenv("CACHE_DB_PATH", str(db_path))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    get_settings.cache_clear()
    reset_cache_for_tests(db_path)
    reset_gemini_runtime_status()
    reset_gee_circuit_breaker()
    reset_initialized_gee_project()
    yield
    get_settings.cache_clear()
    reset_gemini_runtime_status()
    reset_gee_circuit_breaker()
    reset_initialized_gee_project()


@pytest.fixture
def client():
    from app.main import create_app

    app = create_app()
    with TestClient(app) as tc:
        yield tc
