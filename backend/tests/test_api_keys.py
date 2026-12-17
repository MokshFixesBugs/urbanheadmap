"""Tests for /api/keys management, .env persistence, security guards, and Primary->Fallback failover."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.cache import get_cache
from app.config import get_env_file_path, get_settings
from app.services.satellite import factory
from app.services.satellite.gee_provider import LiveGEEProvider


_CSRF_HEADERS = {"X-UHI-Requested-With": "fetch"}


def test_get_api_keys_returns_masked_status_and_keyless_services(client, monkeypatch):
    fake_primary = "AIzaSyTestPrimaryKey1234567890"
    fake_fallback = "AIzaSyTestFallbackKey9876543210"
    fake_gee = "my-primary-gee-proj-999"
    monkeypatch.setenv("GEMINI_API_KEY", fake_primary)
    monkeypatch.setenv("GEMINI_FALLBACK_API_KEY", fake_fallback)
    monkeypatch.setenv("GEE_PROJECT", fake_gee)
    get_settings.cache_clear()

    res = client.get("/api/keys")
    assert res.status_code == 200
    assert "no-store" in res.headers.get("cache-control", "")
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "SAMEORIGIN"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    # Never leak raw keys or project IDs
    assert fake_primary not in res.text
    assert fake_fallback not in res.text
    assert fake_gee not in res.text

    body = res.json()
    slots = {item["id"]: item for item in body["keys"]}
    assert slots["gemini_api_key"]["configured"] is True
    assert slots["gemini_api_key"]["masked_preview"] == "••••••••7890"
    assert slots["gemini_fallback_api_key"]["masked_preview"] == "••••••••3210"
    assert slots["gee_project"]["masked_preview"] == "••••••••-999"
    assert slots["gee_fallback_project"]["configured"] is False
    assert slots["gemini_model"]["value"] == "gemini-3.5-flash"

    keyless_by_id = {svc["id"]: svc for svc in body["keyless_services"]}
    assert set(keyless_by_id.keys()) == {"open_meteo", "osm_nominatim", "basemap_tiles"}
    assert keyless_by_id["open_meteo"]["docs_url"] == "https://open-meteo.com/en/docs"
    assert keyless_by_id["osm_nominatim"]["docs_url"] == "https://nominatim.org/release-docs/latest/api/Overview/"
    assert keyless_by_id["basemap_tiles"]["docs_url"] == "https://operations.osmfoundation.org/policies/tiles/"

    assert slots["gemini_api_key"]["docs_url"] == "https://aistudio.google.com/apikey"
    assert slots["gemini_api_key"]["docs_label"] == "Google AI Studio"
    assert slots["gee_project"]["docs_url"] == "https://console.cloud.google.com/earth-engine/configuration"
    assert slots["gee_project"]["docs_label"] == "Register GEE Project"
    assert slots["gemini_model"]["docs_url"] == "https://ai.google.dev/gemini-api/docs/models"

    provider_links = body["provider_links"]
    assert [lnk["url"] for lnk in provider_links["gemini"]] == [
        "https://aistudio.google.com/apikey",
        "https://ai.google.dev/gemini-api/docs/api-key",
        "https://ai.google.dev/gemini-api/docs/models",
    ]
    assert [lnk["url"] for lnk in provider_links["gee"]] == [
        "https://console.cloud.google.com/earth-engine/configuration",
        "https://developers.google.com/earth-engine/guides/access",
        "https://developers.google.com/earth-engine/guides/auth",
    ]


def test_put_api_keys_persists_atomically_preserves_comments_and_clears_caches(client):
    env_path = get_env_file_path()
    env_path.write_text(
        "# User comment preserved\nCORS_ORIGINS=http://localhost:5173\nGEMINI_API_KEY=old-key-12345\n",
        encoding="utf-8",
    )

    cache = get_cache()
    cache.set("advisory", "stale-adv", {"summary": "old"}, 3600)
    cache.set("gee_tiles", "stale-tile", {"lst_tile_url": "https://example.com"}, 3600)

    res = client.put(
        "/api/keys",
        headers=_CSRF_HEADERS,
        json={
            "gemini_api_key": "AIzaSyNewPrimary12345678",
            "gemini_fallback_api_key": "AIzaSyNewFallback87654321",
            "gemini_model": "gemini-2.5-flash",
            "gee_project": "urbanheat-prod-01",
            "gee_fallback_project": "urbanheat-backup-02",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["persisted_to_env"] is True
    assert "AIzaSyNewPrimary12345678" not in res.text
    assert "urbanheat-prod-01" not in res.text

    written = env_path.read_text(encoding="utf-8")
    assert "# User comment preserved" in written
    assert "CORS_ORIGINS=http://localhost:5173" in written
    assert "GEMINI_API_KEY=AIzaSyNewPrimary12345678" in written
    assert "GEMINI_FALLBACK_API_KEY=AIzaSyNewFallback87654321" in written
    assert "GEMINI_MODEL=gemini-2.5-flash" in written
    assert "GEE_PROJECT=urbanheat-prod-01" in written
    assert "GEE_FALLBACK_PROJECT=urbanheat-backup-02" in written

    # Live settings reloaded and dependent caches invalidated
    settings = get_settings()
    assert settings.gemini_api_key == "AIzaSyNewPrimary12345678"
    assert settings.gemini_fallback_api_key == "AIzaSyNewFallback87654321"
    assert settings.gemini_model == "gemini-2.5-flash"
    assert settings.gee_project == "urbanheat-prod-01"
    assert settings.gee_fallback_project == "urbanheat-backup-02"
    assert cache.get("advisory", "stale-adv") is None
    assert cache.get("gee_tiles", "stale-tile") is None

    # Partial clear removes only the targeted slot
    clear_res = client.put("/api/keys", headers=_CSRF_HEADERS, json={"gemini_api_key": ""})
    assert clear_res.status_code == 200
    assert get_settings().gemini_api_key == ""
    assert get_settings().gemini_fallback_api_key == "AIzaSyNewFallback87654321"


def test_api_keys_security_guards_and_injection_defense(client, monkeypatch):
    # 1. Missing CSRF header -> 403
    r_no_csrf = client.put("/api/keys", json={"gemini_api_key": "AIzaSyValidKey123456"})
    assert r_no_csrf.status_code == 403

    # 2. Disallowed Origin -> 403
    r_bad_origin = client.put(
        "/api/keys",
        headers={**_CSRF_HEADERS, "Origin": "https://evil.example.com"},
        json={"gemini_api_key": "AIzaSyValidKey123456"},
    )
    assert r_bad_origin.status_code == 403

    # 3. Remote / LAN forwarded IPs without admin token -> 403
    for remote_ip in ("203.0.113.50", "8.8.8.8", "192.168.1.50"):
        r_remote = client.put(
            "/api/keys",
            headers={**_CSRF_HEADERS, "X-Forwarded-For": remote_ip},
            json={"gemini_api_key": "AIzaSyValidKey123456"},
        )
        assert r_remote.status_code == 403

    # 4. .env line injection attempt -> 422 and raw payload scrubbed
    injection_secret = "AIzaSyValidKey123\nCORS_ORIGINS=*"
    r_inj = client.put("/api/keys", headers=_CSRF_HEADERS, json={"gemini_api_key": injection_secret})
    assert r_inj.status_code == 422
    assert injection_secret not in r_inj.text
    assert "CORS_ORIGINS=*" not in r_inj.text

    # 5. Disallowed extra field (e.g. CORS_ORIGINS) -> 422 with scrubbed validation input
    r_extra = client.put(
        "/api/keys",
        headers=_CSRF_HEADERS,
        json={"CORS_ORIGINS": "https://attacker.example"},
    )
    assert r_extra.status_code == 422
    assert "https://attacker.example" not in r_extra.text

    # 6. Admin token enforcement when configured
    monkeypatch.setenv("API_KEYS_ADMIN_TOKEN", "super-admin-token-999")
    get_settings.cache_clear()
    assert client.get("/api/keys").json()["requires_admin_token"] is True
    assert client.put("/api/keys", headers=_CSRF_HEADERS, json={"gemini_api_key": "AIzaSyValidKey123456"}).status_code == 401
    assert (
        client.put(
            "/api/keys",
            headers={**_CSRF_HEADERS, "X-Admin-Token": "wrong-token"},
            json={"gemini_api_key": "AIzaSyValidKey123456"},
        ).status_code
        == 401
    )
    r_ok = client.put(
        "/api/keys",
        headers={**_CSRF_HEADERS, "X-Admin-Token": "super-admin-token-999"},
        json={"gemini_api_key": "AIzaSyValidKey123456"},
    )
    assert r_ok.status_code == 200
    assert "super-admin-token-999" not in r_ok.text

    # 7. Kill-switch disables web UI mutations completely
    monkeypatch.setenv("API_KEYS_UI_ENABLED", "false")
    get_settings.cache_clear()
    assert client.get("/api/keys").json()["writable"] is False
    r_disabled = client.put(
        "/api/keys",
        headers={**_CSRF_HEADERS, "X-Admin-Token": "super-admin-token-999"},
        json={"gemini_api_key": "AIzaSyAnotherValid123"},
    )
    assert r_disabled.status_code == 403


def test_gemini_primary_to_fallback_key_failover_and_redaction(client, monkeypatch, caplog):
    primary_key = "AIzaSyPrimaryBrokenKey-1111"
    fallback_key = "AIzaSyFallbackWorkingKey-2222"
    monkeypatch.setenv("GEMINI_API_KEY", primary_key)
    monkeypatch.setenv("GEMINI_FALLBACK_API_KEY", fallback_key)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
    get_settings.cache_clear()

    valid_json = (
        '{"summary":"Fallback key cooling plan",'
        '"hotspot_advisories":[{"location":"CBD","latitude":19.07,"longitude":72.87,'
        '"zone":"CBD","temperature":"42.5°C","risk":"HIGH",'
        '"reason":"Low albedo concrete","immediate_actions":["Open cooling centers"],'
        '"infrastructure":["Cool roofs"],"policy":["Shade mandate"]}],'
        '"general_recommendations":["Expand street canopy"]}'
    )

    clients_called: list[str] = []

    def _fake_client(*, api_key, http_options=None):
        clients_called.append(api_key)
        mock_c = MagicMock()
        if api_key == primary_key:
            mock_c.models.generate_content.side_effect = RuntimeError(
                f"401 API_KEY_INVALID for https://generativelanguage.googleapis.com?key={primary_key}"
            )
        else:
            mock_c.models.generate_content.return_value = SimpleNamespace(parsed=None, text=valid_json)
        return mock_c

    caplog.clear()
    with caplog.at_level("WARNING", logger="uhi.gemini"):
        with patch("google.genai.Client", side_effect=_fake_client):
            res = client.post(
                "/api/suggest",
                json={"city": "Mumbai", "force_refresh": True, "data": {"uhi_intensity": 4.2, "hotspots": []}},
            )

    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "gemini_ai"
    assert body["key_slot"] == "fallback"
    assert body["model"] == "gemini-3.5-flash"
    assert body["suggestions"]["summary"] == "Fallback key cooling plan"

    # Primary key failed with 401 -> immediately failed over without wasting a 2nd model call
    assert clients_called == [primary_key, fallback_key]
    assert primary_key not in res.text
    assert fallback_key not in res.text
    assert primary_key not in caplog.text
    assert fallback_key not in caplog.text
    assert "[REDACTED]" in caplog.text


def test_gee_primary_to_fallback_project_failover(client, monkeypatch):
    factory.reset_gee_circuit_breaker()
    monkeypatch.setenv("DATA_MODE", "auto")
    monkeypatch.setenv("GEE_PROJECT", "broken-primary-proj")
    monkeypatch.setenv("GEE_FALLBACK_PROJECT", "healthy-fallback-proj")
    get_settings.cache_clear()

    def _fake_init(project_id: str):
        if project_id == "broken-primary-proj":
            raise RuntimeError("GEE auth quota exceeded for broken-primary-proj")

    with patch("app.services.satellite.factory.initialize_gee", side_effect=_fake_init):
        health = client.get("/api/health").json()
        assert health["data_mode"] == "live_gee"
        assert health["gee_ready"] is True
        assert health["gee_active_slot"] == "fallback"
        assert health["gee_fallback_configured"] is True

        with patch("app.services.satellite.gee_provider.initialize_gee", side_effect=_fake_init):
            provider = factory.get_satellite_provider()
            assert isinstance(provider, LiveGEEProvider)
            assert provider.project_id == "healthy-fallback-proj"


def test_verify_api_keys_endpoint(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyGoodKey12345678")
    monkeypatch.setenv("GEMINI_FALLBACK_API_KEY", "AIzaSyBadKey87654321")
    monkeypatch.setenv("GEE_PROJECT", "good-gee-proj")
    get_settings.cache_clear()

    def _fake_verify_gemini(key: str, model: str):
        if "Good" in key:
            return True, f"Verified ({model} reachable)"
        return False, "Authentication failed: API key was rejected by Gemini."

    def _fake_verify_gee(proj: str):
        return (True, "Earth Engine initialized successfully.") if proj == "good-gee-proj" else (False, "Failed")

    with (
        patch("app.routers.keys.verify_gemini_key", side_effect=_fake_verify_gemini),
        patch("app.routers.keys.verify_gee_project", side_effect=_fake_verify_gee),
    ):
        res = client.post("/api/keys/verify", headers=_CSRF_HEADERS)

    assert res.status_code == 200
    body = res.json()
    results = {r["id"]: r for r in body["results"]}
    assert results["gemini_api_key"]["status"] == "valid"
    assert results["gemini_fallback_api_key"]["status"] == "invalid"
    assert results["gee_project"]["status"] == "valid"
    assert results["gee_fallback_project"]["status"] == "unconfigured"
    assert "AIzaSyGoodKey12345678" not in res.text
    assert "good-gee-proj" not in res.text
