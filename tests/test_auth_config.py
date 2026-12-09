"""Tests for OAuth configuration loading and startup validation."""
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from circuit_sketcher.api import app as app_module
from circuit_sketcher.api.auth import ConfigError, load_oauth_config


def test_empty_env_gives_no_providers_and_insecure_cookies():
    cfg = load_oauth_config({})
    assert cfg.providers == {}
    assert cfg.public_origin is None
    assert cfg.secure_cookies is False
    assert cfg.github_oauth == "https://github.com"
    assert cfg.github_api == "https://api.github.com"
    assert cfg.google_auth == "https://accounts.google.com"
    assert cfg.google_token == "https://oauth2.googleapis.com"
    assert cfg.google_userinfo == "https://openidconnect.googleapis.com"


@pytest.mark.parametrize("env", [
    {"GITHUB_CLIENT_ID": "id-only"},
    {"GITHUB_CLIENT_SECRET": "secret-only"},
    {"GOOGLE_CLIENT_ID": "id-only"},
    {"GOOGLE_CLIENT_SECRET": "secret-only"},
])
def test_half_configured_provider_is_rejected(env):
    with pytest.raises(ConfigError):
        load_oauth_config({"PUBLIC_ORIGIN": "https://example.org", **env})


def test_enabled_provider_requires_valid_public_origin():
    with pytest.raises(ConfigError):
        load_oauth_config({"GITHUB_CLIENT_ID": "id", "GITHUB_CLIENT_SECRET": "sec"})
    with pytest.raises(ConfigError):
        load_oauth_config({"GITHUB_CLIENT_ID": "id", "GITHUB_CLIENT_SECRET": "sec", "PUBLIC_ORIGIN": "ftp://x"})
    with pytest.raises(ConfigError):
        load_oauth_config({"GITHUB_CLIENT_ID": "id", "GITHUB_CLIENT_SECRET": "sec", "PUBLIC_ORIGIN": "example.org"})


def test_github_only_and_cookie_security_by_scheme():
    local = load_oauth_config({
        "GITHUB_CLIENT_ID": "gid",
        "GITHUB_CLIENT_SECRET": "gsec",
        "PUBLIC_ORIGIN": "http://127.0.0.1:5173/",
    })
    assert list(local.providers) == ["github"]
    assert local.public_origin == "http://127.0.0.1:5173"
    assert local.secure_cookies is False

    prod = load_oauth_config({
        "GITHUB_CLIENT_ID": "gid",
        "GITHUB_CLIENT_SECRET": "gsec",
        "PUBLIC_ORIGIN": "https://circuit-sketcher.duckdns.org",
    })
    assert prod.secure_cookies is True


def test_origin_overrides_require_https_or_loopback():
    for bad in ("http://evil.example", "ftp://127.0.0.1:9000", "not-a-url"):
        with pytest.raises(ConfigError):
            load_oauth_config({"GITHUB_OAUTH_ORIGIN": bad})
    ok = load_oauth_config({
        "GITHUB_OAUTH_ORIGIN": "http://127.0.0.1:9001/",
        "GITHUB_API_ORIGIN": "http://localhost:9002",
        "GOOGLE_AUTH_ORIGIN": "https://auth.example.org",
    })
    assert ok.github_oauth == "http://127.0.0.1:9001"
    assert ok.github_api == "http://localhost:9002"
    assert ok.google_auth == "https://auth.example.org"


def test_https_live_runs_without_database_url_is_rejected():
    with pytest.raises(ConfigError):
        load_oauth_config({
            "LIVE_RUNS": "1",
            "PUBLIC_ORIGIN": "https://circuit-sketcher.duckdns.org",
        })
    # Local http live runs without DATABASE_URL remain valid (InMemoryAuthStore).
    local = load_oauth_config({"LIVE_RUNS": "1", "PUBLIC_ORIGIN": "http://127.0.0.1:5173"})
    assert local.secure_cookies is False


def test_lifespan_fails_fast_on_half_configured_provider(monkeypatch):
    monkeypatch.setenv("GITHUB_CLIENT_ID", "id-only")
    monkeypatch.delenv("GITHUB_CLIENT_SECRET", raising=False)
    with pytest.raises(ConfigError):
        with TestClient(app_module.app):
            pass


def test_invalid_quota_env_falls_back_to_defaults(monkeypatch, caplog):
    from circuit_sketcher.api.session import limits, next_reset_iso

    monkeypatch.setenv("USER_DAILY_RUNS", "not-a-number")
    monkeypatch.setenv("GLOBAL_DAILY_RUNS", "0")
    assert limits() == (10, 100)
    assert "USER_DAILY_RUNS" in caplog.text and "GLOBAL_DAILY_RUNS" in caplog.text
    assert next_reset_iso(datetime(2026, 12, 9, tzinfo=UTC).date()) == "2026-12-10T00:00:00Z"
