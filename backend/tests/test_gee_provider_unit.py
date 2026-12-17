"""Unit tests for GEE provider helpers and factory circuit breaker (no network calls)."""
from unittest.mock import MagicMock, patch

import pytest

from app.config import get_settings
from app.services.satellite import factory
from app.services.satellite.fallback_provider import FallbackSatelliteProvider


def test_factory_auto_unconfigured_and_forced_fallback(monkeypatch):
    factory.reset_gee_circuit_breaker()
    monkeypatch.setenv("DATA_MODE", "auto")
    monkeypatch.setenv("GEE_PROJECT", "")
    get_settings.cache_clear()
    p1 = factory.get_satellite_provider()
    assert isinstance(p1, FallbackSatelliteProvider)
    assert p1.reason == "gee_unconfigured"

    monkeypatch.setenv("DATA_MODE", "fallback")
    get_settings.cache_clear()
    p2 = factory.get_satellite_provider()
    assert isinstance(p2, FallbackSatelliteProvider)
    assert p2.reason == "forced_fallback"


def test_factory_gee_mode_requires_project(monkeypatch):
    factory.reset_gee_circuit_breaker()
    monkeypatch.setenv("DATA_MODE", "gee")
    monkeypatch.setenv("GEE_PROJECT", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="GEE_PROJECT"):
        factory.get_satellite_provider()


def test_factory_circuit_breaker_caches_failure_and_sanitizes_error(monkeypatch):
    factory.reset_gee_circuit_breaker()
    monkeypatch.setenv("DATA_MODE", "auto")
    monkeypatch.setenv("GEE_PROJECT", "demo-proj")
    get_settings.cache_clear()

    with patch("app.services.satellite.factory.LiveGEEProvider", side_effect=RuntimeError("secret credential token leaked")) as mocked:
        p1 = factory.get_satellite_provider()
        p2 = factory.get_satellite_provider()

    assert mocked.call_count == 1
    assert isinstance(p1, FallbackSatelliteProvider)
    assert isinstance(p2, FallbackSatelliteProvider)
    assert p1.reason == "gee_unavailable"
    status = factory.get_gee_status()
    assert status["gee_error"] is not None
    assert "secret credential token" not in status["gee_error"]

    factory.reset_gee_circuit_breaker()
    get_settings.cache_clear()


def test_merged_landsat_collection_uses_exclusive_upper_bound():
    from app.services.satellite import gee_provider

    fake_col = MagicMock()
    fake_col.filterBounds.return_value = fake_col
    fake_col.filterDate.return_value = fake_col
    fake_col.filter.return_value = fake_col
    fake_col.sort.return_value = fake_col
    fake_col.limit.return_value = fake_col
    fake_col.map.return_value = fake_col
    fake_col.merge.return_value = fake_col

    with (
        patch.object(gee_provider.ee, "ImageCollection", return_value=fake_col),
        patch.object(gee_provider.ee.Filter, "lt", return_value="CLOUD_OK") as lt_mock,
    ):
        gee_provider._merged_landsat_collection(
            geometry="GEOM",
            start_date="2024-01-01",
            end_date="2025-01-01",
            max_cloud_cover=35,
        )

    fake_col.filterDate.assert_any_call("2024-01-01", "2025-01-01")
    fake_col.sort.assert_any_call("system:time_start", False)
    fake_col.limit.assert_any_call(30)
    lt_mock.assert_any_call("CLOUD_COVER", 35)
