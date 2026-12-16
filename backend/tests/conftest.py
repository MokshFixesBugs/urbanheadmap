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
from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch):
    """Isolate cache DB, force fallback_demo mode, disable rate limits for fast tests."""
    db_path = tmp_path / "test_uhi.db"
    monkeypatch.setenv("DATA_MODE", "fallback")
    monkeypatch.setenv("GEE_PROJECT", "")
    monkeypatch.setenv("CACHE_DB_PATH", str(db_path))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    get_settings.cache_clear()
    reset_cache_for_tests(db_path)
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    from app.main import create_app

    app = create_app()
    with TestClient(app) as tc:
        yield tc
