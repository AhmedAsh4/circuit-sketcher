"""Tests for OAuth login, callback, /api/config, /api/auth/me, and logout."""
import base64
import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from circuit_sketcher.api import app as app_module
from circuit_sketcher.api.limits import RateLimiter
from circuit_sketcher.api.store import InMemoryAuthStore


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def auth_client(monkeypatch):
    clock = _Clock()
    store = InMemoryAuthStore(clock=clock)
    app_module.app.state.auth_store = store
    app_module.app.state.auth_limiter = RateLimiter(rate=0.5, burst=10)
    monkeypatch.setenv("LIVE_RUNS", "1")
    monkeypatch.setenv("PUBLIC_ORIGIN", "http://127.0.0.1:5173")
    monkeypatch.setenv("GITHUB_CLIENT_ID", "gh-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "gh-secret")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "gg-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "gg-secret")
    client = TestClient(app_module.app)
    yield client, store, clock
    app_module.app.state.auth_store = InMemoryAuthStore()
    app_module.app.state.auth_limiter = RateLimiter(rate=0.5, burst=10)
    app_module.app.state.oauth_http = httpx.Client(timeout=10.0, follow_redirects=False)


def _set_mock_http(handler):
    app_module.app.state.oauth_http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("utf-8")).digest()).rstrip(b"=").decode("ascii")


def test_config_and_me_off_and_on(auth_client, monkeypatch):
    client, _, _ = auth_client
    r = client.get("/api/config")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert r.json() == {"live_runs": True, "providers": ["github", "google"]}

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.headers["cache-control"] == "no-store"
    assert me.json() == {"user": None, "csrf_token": None, "quota": None}

    monkeypatch.delenv("LIVE_RUNS", raising=False)
    assert client.get("/api/config").json() == {"live_runs": False, "providers": []}
    assert client.get("/api/auth/me").json() == {"user": None, "csrf_token": None, "quota": None}


def test_login_checks_kill_switch_provider_and_rate_limit(auth_client, monkeypatch):
    client, _, _ = auth_client
    assert client.get("/api/auth/login/nope", follow_redirects=False).status_code == 404

    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    assert client.get("/api/auth/login/google", follow_redirects=False).status_code == 404

    monkeypatch.delenv("LIVE_RUNS", raising=False)
    assert client.get("/api/auth/login/github", follow_redirects=False).status_code == 403

    monkeypatch.setenv("LIVE_RUNS", "1")
    app_module.app.state.auth_limiter = RateLimiter(rate=0, burst=10)
    codes = [client.get("/api/auth/login/github", follow_redirects=False).status_code for _ in range(11)]
    assert codes[:10] == [302] * 10 and codes[10] == 429


def test_login_redirect_params_and_cookie_attributes(auth_client, monkeypatch):
    client, _, _ = auth_client
    r_gh = client.get("/api/auth/login/github", follow_redirects=False)
    assert r_gh.status_code == 302
    loc = urlparse(r_gh.headers["location"])
    qs = parse_qs(loc.query)
    assert loc.netloc == "github.com" and loc.path == "/login/oauth/authorize"
    assert qs["client_id"] == ["gh-id"]
    assert qs["redirect_uri"] == ["http://127.0.0.1:5173/api/auth/callback/github"]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["scope"] == ["read:user"]
    assert "state" in qs and "code_challenge" in qs

    cookie_hdr = r_gh.headers["set-cookie"]
    assert "cs_oauth=" in cookie_hdr
    assert "HttpOnly" in cookie_hdr
    assert "Path=/api/auth" in cookie_hdr
    assert "Max-Age=600" in cookie_hdr
    assert "samesite=lax" in cookie_hdr.lower()
    assert "Secure" not in cookie_hdr

    # Google authorize URL and Secure cookie under https PUBLIC_ORIGIN.
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://circuit-sketcher.duckdns.org")
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    r_gg = client.get("/api/auth/login/google", follow_redirects=False)
    assert r_gg.status_code == 302
    gg_loc = urlparse(r_gg.headers["location"])
    gg_qs = parse_qs(gg_loc.query)
    assert gg_loc.netloc == "accounts.google.com" and gg_loc.path == "/o/oauth2/v2/auth"
    assert gg_qs["response_type"] == ["code"]
    assert gg_qs["scope"] == ["openid profile"]
    assert gg_qs["redirect_uri"] == ["https://circuit-sketcher.duckdns.org/api/auth/callback/google"]
    assert "Secure" in r_gg.headers["set-cookie"]


def test_github_callback_happy_path_sets_session_and_me_reports_quota(auth_client):
    client, store, _ = auth_client
    captured = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "github.com" and req.url.path == "/login/oauth/access_token":
            body = parse_qs(req.content.decode("utf-8"))
            captured["verifier"] = body["code_verifier"][0]
            captured["code"] = body["code"][0]
            return httpx.Response(200, json={"access_token": "gho_secret_token"})
        if req.url.host == "api.github.com" and req.url.path == "/user":
            assert req.headers["authorization"] == "Bearer gho_secret_token"
            return httpx.Response(200, json={"id": 4242, "login": "alice"})
        raise AssertionError(f"unexpected request {req.url}")

    _set_mock_http(handler)
    login = client.get("/api/auth/login/github", follow_redirects=False)
    qs = parse_qs(urlparse(login.headers["location"]).query)
    state, challenge = qs["state"][0], qs["code_challenge"][0]

    cb = client.get(f"/api/auth/callback/github?code=auth-code-1&state={state}", follow_redirects=False)
    assert cb.status_code == 302
    assert cb.headers["location"] == "/"
    assert _s256(captured["verifier"]) == challenge
    assert captured["code"] == "auth-code-1"

    set_cookies = cb.headers.get_list("set-cookie")
    sess_cookie = next(c for c in set_cookies if c.startswith("cs_session="))
    oauth_clear = next(c for c in set_cookies if c.startswith("cs_oauth="))
    assert "Path=/" in sess_cookie and "Max-Age=1209600" in sess_cookie and "HttpOnly" in sess_cookie
    assert "Max-Age=0" in oauth_clear and "Path=/api/auth" in oauth_clear

    me = client.get("/api/auth/me").json()
    assert me["user"]["provider"] == "github"
    assert me["user"]["display_name"] == "alice"
    assert isinstance(me["csrf_token"], str) and len(me["csrf_token"]) >= 20
    expected_reset = (datetime.now(UTC).date() + timedelta(days=1)).isoformat() + "T00:00:00Z"
    assert me["quota"] == {
        "used": 0,
        "limit": 10,
        "remaining": 10,
        "resets_at": expected_reset,
        "global_exhausted": False,
    }

    # Replaying the same state fails.
    replay = client.get(f"/api/auth/callback/github?code=auth-code-1&state={state}", follow_redirects=False)
    assert replay.status_code == 302
    assert replay.headers["location"] == "/?auth_error=failed"


def test_google_callback_happy_path(auth_client):
    client, _, _ = auth_client

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.googleapis.com" and req.url.path == "/token":
            return httpx.Response(200, json={"access_token": "goog_tok"})
        if req.url.host == "openidconnect.googleapis.com" and req.url.path == "/v1/userinfo":
            assert req.headers["authorization"] == "Bearer goog_tok"
            return httpx.Response(200, json={"sub": "998877", "name": "Bob Builder"})
        raise AssertionError(f"unexpected request {req.url}")

    _set_mock_http(handler)
    login = client.get("/api/auth/login/google", follow_redirects=False)
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    cb = client.get(f"/api/auth/callback/google?code=c2&state={state}", follow_redirects=False)
    assert cb.status_code == 302 and cb.headers["location"] == "/"
    assert client.get("/api/auth/me").json()["user"]["display_name"] == "Bob Builder"


def test_callback_rejects_wrong_provider_bad_cookie_and_expired_state(auth_client):
    client, _, clock = auth_client
    login = client.get("/api/auth/login/github", follow_redirects=False)
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]

    # Wrong provider must consume state or fail cleanly without issuing session.
    wrong = client.get(f"/api/auth/callback/google?code=c&state={state}", follow_redirects=False)
    assert wrong.status_code == 302 and wrong.headers["location"] == "/?auth_error=failed"

    # Missing cs_oauth cookie.
    login2 = client.get("/api/auth/login/github", follow_redirects=False)
    state2 = parse_qs(urlparse(login2.headers["location"]).query)["state"][0]
    client.cookies.delete("cs_oauth")
    no_cookie = client.get(f"/api/auth/callback/github?code=c&state={state2}", follow_redirects=False)
    assert no_cookie.status_code == 302 and no_cookie.headers["location"] == "/?auth_error=failed"

    # Expired state.
    login3 = client.get("/api/auth/login/github", follow_redirects=False)
    state3 = parse_qs(urlparse(login3.headers["location"]).query)["state"][0]
    clock.now += timedelta(minutes=11)
    expired = client.get(f"/api/auth/callback/github?code=c&state={state3}", follow_redirects=False)
    assert expired.status_code == 302 and expired.headers["location"] == "/?auth_error=failed"


def test_callback_cancel_deletes_state_and_redirects_cancelled(auth_client):
    client, _, _ = auth_client
    login = client.get("/api/auth/login/github", follow_redirects=False)
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    cancel = client.get(f"/api/auth/callback/github?error=access_denied&state={state}", follow_redirects=False)
    assert cancel.status_code == 302
    assert cancel.headers["location"] == "/?auth_error=cancelled"
    assert client.get(f"/api/auth/callback/github?code=x&state={state}", follow_redirects=False).headers["location"] == "/?auth_error=failed"


def test_callback_upstream_errors_fail_safely_and_never_log_tokens(auth_client, caplog):
    client, _, _ = auth_client
    caplog.set_level(logging.INFO)

    # Token endpoint 500.
    _set_mock_http(lambda req: httpx.Response(500, json={"error": "server_error"}))
    s1 = parse_qs(urlparse(client.get("/api/auth/login/github", follow_redirects=False).headers["location"]).query)["state"][0]
    r1 = client.get(f"/api/auth/callback/github?code=c1&state={s1}", follow_redirects=False)
    assert r1.status_code == 302 and r1.headers["location"] == "/?auth_error=failed"

    # Userinfo missing id, access token must never appear in logs.
    secret_tok = "gho_super_secret_token_98765"

    def missing_id(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": secret_tok})
        return httpx.Response(200, json={"login": "no-id"})

    _set_mock_http(missing_id)
    s2 = parse_qs(urlparse(client.get("/api/auth/login/github", follow_redirects=False).headers["location"]).query)["state"][0]
    r2 = client.get(f"/api/auth/callback/github?code=c2&state={s2}", follow_redirects=False)
    assert r2.status_code == 302 and r2.headers["location"] == "/?auth_error=failed"
    assert secret_tok not in caplog.text


def test_expired_session_gives_null_user_and_logout_revokes_with_csrf_and_origin(auth_client, monkeypatch):
    client, _, clock = auth_client

    # Signed out logout -> 401; with LIVE_RUNS off -> 403.
    assert client.post("/api/auth/logout").status_code == 401
    monkeypatch.delenv("LIVE_RUNS", raising=False)
    assert client.post("/api/auth/logout").status_code == 403
    monkeypatch.setenv("LIVE_RUNS", "1")

    _set_mock_http(lambda req: (
        httpx.Response(200, json={"access_token": "tok"})
        if req.url.path == "/login/oauth/access_token"
        else httpx.Response(200, json={"id": 1, "login": "alice"})
    ))
    state = parse_qs(urlparse(client.get("/api/auth/login/github", follow_redirects=False).headers["location"]).query)["state"][0]
    client.get(f"/api/auth/callback/github?code=c&state={state}", follow_redirects=False)
    csrf = client.get("/api/auth/me").json()["csrf_token"]

    # Missing / wrong CSRF -> 403.
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    # Evil Origin -> 403.
    assert client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"},
    ).status_code == 403

    # Valid logout -> 200, clears cookie, revokes session.
    out = client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:5173"},
    )
    assert out.status_code == 200 and out.json() == {"ok": True}
    assert "Max-Age=0" in out.headers["set-cookie"]
    assert client.get("/api/auth/me").json()["user"] is None

    # Expired session gives null user.
    state2 = parse_qs(urlparse(client.get("/api/auth/login/github", follow_redirects=False).headers["location"]).query)["state"][0]
    client.get(f"/api/auth/callback/github?code=c&state={state2}", follow_redirects=False)
    assert client.get("/api/auth/me").json()["user"]["display_name"] == "alice"
    clock.now += timedelta(days=15)
    assert client.get("/api/auth/me").json() == {"user": None, "csrf_token": None, "quota": None}


def test_non_ascii_csrf_header_returns_403_not_500(auth_client):
    client, _, _ = auth_client
    _set_mock_http(lambda req: (
        httpx.Response(200, json={"access_token": "tok"})
        if req.url.path == "/login/oauth/access_token"
        else httpx.Response(200, json={"id": 1, "login": "alice"})
    ))
    state = parse_qs(urlparse(client.get("/api/auth/login/github", follow_redirects=False).headers["location"]).query)["state"][0]
    client.get(f"/api/auth/callback/github?code=c&state={state}", follow_redirects=False)

    res = client.post("/api/auth/logout", headers=[(b"x-csrf-token", b"\xe9")])
    assert res.status_code == 403
