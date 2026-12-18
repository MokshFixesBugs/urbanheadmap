"""Tests for request-scoped browser BYOK headers, secret redaction, and unified SPA serving."""
from __future__ import annotations

import base64
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


_CSRF_HEADERS = {"X-UHI-Requested-With": "fetch"}


def _encode_b64_json(obj: dict) -> str:
    raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def test_browser_keys_headers_ignored_when_disabled(client, monkeypatch):
    monkeypatch.setenv("BROWSER_KEYS_ENABLED", "false")
    get_settings.cache_clear()

    res = client.get("/api/health", headers={"X-UHI-Gemini-Key": "AIzaSyIgnoredHeaderKey12345"})
    assert res.status_code == 200
    assert res.json()["gemini_configured"] is False


def test_browser_keys_health_status_suggest_verify_and_redaction(client, monkeypatch, caplog):
    monkeypatch.setenv("DATA_MODE", "auto")
    monkeypatch.setenv("BROWSER_KEYS_ENABLED", "true")
    monkeypatch.setenv("API_KEYS_ALLOW_REMOTE", "false")
    monkeypatch.delenv("API_KEYS_ADMIN_TOKEN", raising=False)
    get_settings.cache_clear()

    browser_gemini_key = "AIzaSyBrowserUserKey-77889900"
    browser_gee_proj = "browser-user-gee-proj-42"
    fake_sa_json = {
        "type": "service_account",
        "project_id": browser_gee_proj,
        "private_key_id": "privkeyid-9999",
        "private_key": "-----BEGIN PRIVATE KEY-----\nSUPERSECRETKEY\n-----END PRIVATE KEY-----\n",
        "client_email": "uhi-bot@browser-user-gee-proj-42.iam.gserviceaccount.com",
    }
    browser_headers = {
        "X-UHI-Gemini-Key": browser_gemini_key,
        "X-UHI-Gemini-Model": "gemini-2.5-flash",
        "X-UHI-GEE-Project": browser_gee_proj,
        "X-UHI-GEE-Credentials": _encode_b64_json(fake_sa_json),
    }

    # 1. Isolation: visitor WITHOUT headers sees unconfigured state
    plain_health = client.get("/api/health")
    assert plain_health.status_code == 200
    assert plain_health.json()["gemini_configured"] is False
    assert plain_health.json()["gee_configured"] is False

    # 2. Visitor WITH browser headers sees their own status (masked, never leaking raw secrets)
    with patch("app.services.satellite.factory.initialize_gee") as mock_gee_init:
        user_health = client.get("/api/health", headers=browser_headers)
        assert user_health.status_code == 200
        h_body = user_health.json()
        assert h_body["gemini_configured"] is True
        assert h_body["gemini_model"] == "gemini-2.5-flash"
        assert h_body["gee_configured"] is True
        assert h_body["gee_ready"] is True
        assert h_body["data_mode"] == "live_gee"
        assert mock_gee_init.called

        keys_res = client.get("/api/keys", headers=browser_headers)
        assert keys_res.status_code == 200
        assert browser_gemini_key not in keys_res.text
        assert browser_gee_proj not in keys_res.text
        assert "SUPERSECRETKEY" not in keys_res.text
        k_body = keys_res.json()
        assert k_body["browser_keys_enabled"] is True
        slots = {s["id"]: s for s in k_body["keys"]}
        assert slots["gemini_api_key"]["source"] == "browser"
        assert slots["gemini_api_key"]["masked_preview"] == "••••••••9900"
        assert slots["gemini_model"]["source"] == "browser"
        assert slots["gemini_model"]["value"] == "gemini-2.5-flash"
        assert slots["gee_project"]["source"] == "browser"
        assert slots["gee_credentials_json"]["source"] == "browser"
        assert slots["gee_credentials_json"]["configured"] is True
        assert slots["gee_credentials_json"]["masked_preview"] == "SA ••••-bot"

    # 3. Remote PUT /api/keys is STILL blocked (protects server .env)
    remote_put = client.put(
        "/api/keys",
        headers={**_CSRF_HEADERS, "X-Forwarded-For": "203.0.113.77"},
        json={"gemini_api_key": browser_gemini_key},
    )
    assert remote_put.status_code == 403

    # 4. Remote POST /api/keys/verify IS allowed in browser key mode (read-only check with CSRF guard)
    remote_verify_no_csrf = client.post(
        "/api/keys/verify",
        headers={**browser_headers, "X-Forwarded-For": "203.0.113.77"},
    )
    assert remote_verify_no_csrf.status_code == 403

    with (
        patch("app.routers.keys.verify_gemini_key", return_value=(True, "Verified (gemini-2.5-flash reachable)")) as mock_vg,
        patch("app.routers.keys.verify_gee_project", return_value=(True, "Earth Engine initialized successfully.")) as mock_vgee,
        patch("app.services.satellite.factory.initialize_gee"),
    ):
        remote_verify = client.post(
            "/api/keys/verify",
            headers={**browser_headers, **_CSRF_HEADERS, "X-Forwarded-For": "203.0.113.77"},
        )
        assert remote_verify.status_code == 200
        assert browser_gemini_key not in remote_verify.text
        assert "SUPERSECRETKEY" not in remote_verify.text
        v_results = {r["id"]: r for r in remote_verify.json()["results"]}
        assert v_results["gemini_api_key"]["status"] == "valid"
        assert v_results["gee_project"]["status"] == "valid"
        mock_vg.assert_called_once_with(browser_gemini_key, "gemini-2.5-flash")
        assert mock_vgee.call_args[0][0] == browser_gee_proj

    # 5. POST /api/suggest uses browser key and redacts it on errors
    valid_json = (
        '{"summary":"Browser key cooling plan",'
        '"hotspot_advisories":[{"location":"CBD","latitude":28.61,"longitude":77.21,'
        '"zone":"CBD","temperature":"43.0°C","risk":"HIGH",'
        '"reason":"Impervious core","immediate_actions":["Open cooling centers"],'
        '"infrastructure":["Cool roofs"],"policy":["Shade mandate"]}],'
        '"general_recommendations":["Expand canopy"]}'
    )
    seen_keys: list[str] = []

    def _fake_client(*, api_key, http_options=None):
        seen_keys.append(api_key)
        m = MagicMock()
        m.models.generate_content.return_value = SimpleNamespace(parsed=None, text=valid_json)
        return m

    with patch("google.genai.Client", side_effect=_fake_client):
        sug = client.post(
            "/api/suggest",
            headers=browser_headers,
            json={"city": "Delhi", "force_refresh": True, "data": {"uhi_intensity": 4.8, "hotspots": []}},
        )
    assert sug.status_code == 200
    assert sug.json()["source"] == "gemini_ai"
    assert sug.json()["model"] == "gemini-2.5-flash"
    assert seen_keys == [browser_gemini_key]
    assert browser_gemini_key not in sug.text

    # Redaction check on browser key failure
    def _failing_client(*, api_key, http_options=None):
        m = MagicMock()
        m.models.generate_content.side_effect = RuntimeError(f"401 invalid key {api_key}")
        return m

    caplog.clear()
    with caplog.at_level("WARNING", logger="uhi.gemini"):
        with patch("google.genai.Client", side_effect=_failing_client):
            sug_fail = client.post(
                "/api/suggest",
                headers=browser_headers,
                json={"city": "Chennai", "force_refresh": True, "data": {"uhi_intensity": 4.1, "hotspots": []}},
            )
    assert sug_fail.status_code == 200
    assert sug_fail.json()["source"] == "rule_based_fallback"
    assert browser_gemini_key not in caplog.text
    assert "[REDACTED]" in caplog.text


def test_unified_spa_serving_assets_and_traversal_defense(tmp_path, monkeypatch):
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><html><body>UHI SPA ROOT</body></html>", encoding="utf-8")
    (dist_dir / "favicon.ico").write_bytes(b"ICO")
    (assets_dir / "app-abc123.js").write_text("console.log('uhi');", encoding="utf-8")
    (tmp_path / "outside.txt").write_text("TOP SECRET OUTSIDE", encoding="utf-8")

    monkeypatch.setenv("FRONTEND_DIST_DIR", str(dist_dir))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("DATA_MODE", "fallback")
    get_settings.cache_clear()

    spa_app = create_app()
    with TestClient(spa_app) as spa_client:
        r_root = spa_client.get("/")
        assert r_root.status_code == 200
        assert "UHI SPA ROOT" in r_root.text
        assert r_root.headers.get("cache-control") == "no-cache"

        r_head = spa_client.head("/")
        assert r_head.status_code == 200

        r_route = spa_client.get("/results?city=Delhi")
        assert r_route.status_code == 200
        assert "UHI SPA ROOT" in r_route.text

        r_asset = spa_client.get("/assets/app-abc123.js")
        assert r_asset.status_code == 200
        assert "console.log('uhi');" in r_asset.text
        assert "immutable" in (r_asset.headers.get("cache-control") or "")

        r_icon = spa_client.get("/favicon.ico")
        assert r_icon.status_code == 200
        assert r_icon.content == b"ICO"

        r_api_404 = spa_client.get("/api/nonexistent-endpoint")
        assert r_api_404.status_code == 404
        assert r_api_404.json()["error"] == "Not found"

        r_traversal = spa_client.get("/%2e%2e/outside.txt")
        assert "TOP SECRET OUTSIDE" not in r_traversal.text
