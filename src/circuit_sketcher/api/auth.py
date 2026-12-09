"""OAuth 2.0 (Authorization Code + PKCE S256) configuration and HTTP routes for GitHub and Google."""
import base64
import hmac
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlencode, urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from .session import (
    FORBIDDEN,
    OAUTH_COOKIE,
    OAUTH_TTL_S,
    SESSION_COOKIE,
    SESSION_TTL_S,
    current_session,
    limits,
    live_runs,
    new_secret,
    next_reset_iso,
    require_csrf,
    sha256,
    utc_today,
)

logger = logging.getLogger(__name__)

_PROVIDER_ORDER = ("github", "google")
_DEFAULT_ORIGINS = {
    "github_oauth": ("GITHUB_OAUTH_ORIGIN", "https://github.com"),
    "github_api": ("GITHUB_API_ORIGIN", "https://api.github.com"),
    "google_auth": ("GOOGLE_AUTH_ORIGIN", "https://accounts.google.com"),
    "google_token": ("GOOGLE_TOKEN_ORIGIN", "https://oauth2.googleapis.com"),
    "google_userinfo": ("GOOGLE_USERINFO_ORIGIN", "https://openidconnect.googleapis.com"),
}


class ConfigError(ValueError):
    """Raised when OAuth or production persistence configuration is incomplete or unsafe."""


@dataclass(frozen=True)
class ProviderConfig:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class OAuthConfig:
    public_origin: str | None
    providers: dict[str, ProviderConfig]
    github_oauth: str
    github_api: str
    google_auth: str
    google_token: str
    google_userinfo: str
    secure_cookies: bool


def _parse_origin(raw: str, name: str, *, allow_any_http: bool) -> str:
    origin = raw.strip().rstrip("/")
    parsed = urlparse(origin)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.netloc
        or parsed.path
        or parsed.params
        or parsed.query
        or parsed.fragment
    ):
        raise ConfigError(f"{name} must be a valid http:// or https:// origin with no path.")
    if not allow_any_http and parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ConfigError(f"{name} must use https:// or host 127.0.0.1/localhost.")
    return origin


def load_oauth_config(env: Mapping[str, str]) -> OAuthConfig:
    """Parse and validate OAuth and origin settings from environment variables."""
    providers: dict[str, ProviderConfig] = {}
    for name, id_key, sec_key in (
        ("github", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"),
        ("google", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
    ):
        cid = env.get(id_key, "").strip()
        csec = env.get(sec_key, "").strip()
        if bool(cid) != bool(csec):
            raise ConfigError(f"{id_key} and {sec_key} must both be set or both unset.")
        if cid:
            providers[name] = ProviderConfig(client_id=cid, client_secret=csec)

    raw_public = env.get("PUBLIC_ORIGIN", "").strip()
    public_origin = _parse_origin(raw_public, "PUBLIC_ORIGIN", allow_any_http=True) if raw_public else None
    if providers and public_origin is None:
        raise ConfigError("PUBLIC_ORIGIN must be set when an OAuth provider is configured.")

    origins: dict[str, str] = {}
    for field, (env_key, default) in _DEFAULT_ORIGINS.items():
        override = env.get(env_key, "").strip()
        origins[field] = _parse_origin(override, env_key, allow_any_http=False) if override else default

    secure_cookies = bool(public_origin and public_origin.startswith("https://"))
    if env.get("LIVE_RUNS") == "1" and secure_cookies and not env.get("DATABASE_URL", "").strip():
        raise ConfigError("DATABASE_URL is required when LIVE_RUNS=1 with an https PUBLIC_ORIGIN.")

    return OAuthConfig(
        public_origin=public_origin,
        providers=providers,
        secure_cookies=secure_cookies,
        **origins,
    )


def code_challenge(verifier: str) -> str:
    """PKCE S256 code_challenge for `verifier` without base64 padding."""
    return base64.urlsafe_b64encode(sha256(verifier)).rstrip(b"=").decode("ascii")


def _clear_cookie(response: Response, name: str, *, path: str, secure: bool) -> None:
    response.set_cookie(
        name,
        "",
        max_age=0,
        expires=0,
        httponly=True,
        samesite="lax",
        secure=secure,
        path=path,
    )


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _authorize_url(cfg: OAuthConfig, provider: str, state: str, challenge: str) -> str:
    creds = cfg.providers[provider]
    redirect_uri = f"{cfg.public_origin}/api/auth/callback/{provider}"
    if provider == "github":
        query = urlencode({
            "client_id": creds.client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "read:user",
        })
        return f"{cfg.github_oauth}/login/oauth/authorize?{query}"
    query = urlencode({
        "client_id": creds.client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid profile",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    return f"{cfg.google_auth}/o/oauth2/v2/auth?{query}"


def _exchange_github(http: httpx.Client, cfg: OAuthConfig, code: str, verifier: str) -> tuple[str, str]:
    creds = cfg.providers["github"]
    redirect_uri = f"{cfg.public_origin}/api/auth/callback/github"
    tok_resp = http.post(
        f"{cfg.github_oauth}/login/oauth/access_token",
        data={
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
        headers={"Accept": "application/json"},
    )
    if tok_resp.status_code != 200:
        raise ValueError(f"token status {tok_resp.status_code}")
    access_token = tok_resp.json().get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("missing access_token")

    user_resp = http.get(
        f"{cfg.github_api}/user",
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json"},
    )
    if user_resp.status_code != 200:
        raise ValueError(f"userinfo status {user_resp.status_code}")
    profile = user_resp.json()
    if not isinstance(profile, dict):
        raise ValueError("invalid profile")
    uid = profile.get("id")
    if isinstance(uid, bool) or not isinstance(uid, (int, str)) or not str(uid):
        raise ValueError("missing id")
    name = next(
        (v for v in (profile.get("login"), profile.get("name")) if isinstance(v, str) and v.strip()),
        "GitHub user",
    )
    return str(uid), name


def _exchange_google(http: httpx.Client, cfg: OAuthConfig, code: str, verifier: str) -> tuple[str, str]:
    creds = cfg.providers["google"]
    redirect_uri = f"{cfg.public_origin}/api/auth/callback/google"
    tok_resp = http.post(
        f"{cfg.google_token}/token",
        data={
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
        },
        headers={"Accept": "application/json"},
    )
    if tok_resp.status_code != 200:
        raise ValueError(f"token status {tok_resp.status_code}")
    access_token = tok_resp.json().get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("missing access_token")

    user_resp = http.get(
        f"{cfg.google_userinfo}/v1/userinfo",
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
    )
    if user_resp.status_code != 200:
        raise ValueError(f"userinfo status {user_resp.status_code}")
    profile = user_resp.json()
    if not isinstance(profile, dict):
        raise ValueError("invalid profile")
    sub = profile.get("sub")
    if not isinstance(sub, str) or not sub:
        raise ValueError("missing sub")
    name = next(
        (v for v in (profile.get("name"), profile.get("given_name")) if isinstance(v, str) and v.strip()),
        "Google user",
    )
    return sub, name


router = APIRouter()


@router.get("/api/config")
def get_config() -> JSONResponse:
    cfg = load_oauth_config(os.environ)
    is_live = live_runs()
    providers = [p for p in _PROVIDER_ORDER if p in cfg.providers] if is_live else []
    return JSONResponse({"live_runs": is_live, "providers": providers}, headers={"Cache-Control": "no-store"})


@router.get("/api/auth/me")
def get_me(request: Request) -> JSONResponse:
    session = current_session(request)
    if session is None:
        return JSONResponse(
            {"user": None, "csrf_token": None, "quota": None},
            headers={"Cache-Control": "no-store"},
        )
    user_limit, global_limit = limits()
    u = request.app.state.auth_store.usage(session.user.id, utc_today())
    return JSONResponse(
        {
            "user": {
                "id": str(session.user.id),
                "provider": session.user.provider,
                "display_name": session.user.display_name,
            },
            "csrf_token": session.csrf_token,
            "quota": {
                "used": u.used,
                "limit": user_limit,
                "remaining": max(0, user_limit - u.used),
                "resets_at": next_reset_iso(),
                "global_exhausted": u.global_used >= global_limit,
            },
        },
        headers={"Cache-Control": "no-store"},
    )


def _require_provider_and_limit(request: Request, provider: str) -> OAuthConfig:
    if not live_runs():
        raise HTTPException(403, FORBIDDEN)
    cfg = load_oauth_config(os.environ)
    if provider not in cfg.providers:
        raise HTTPException(404, "Sign-in provider is not available.")
    if not request.app.state.auth_limiter.allow(_client_key(request)):
        raise HTTPException(429, "Too many sign-in attempts. Wait a moment and try again.")
    return cfg


@router.get("/api/auth/login/{provider}")
def login(request: Request, provider: str) -> RedirectResponse:
    cfg = _require_provider_and_limit(request, provider)
    store = request.app.state.auth_store
    store.prune_expired()
    state = new_secret()
    verifier = new_secret()
    nonce = new_secret()
    store.put_oauth_state(sha256(state), provider, verifier, sha256(nonce), ttl_s=OAUTH_TTL_S)
    resp = RedirectResponse(
        _authorize_url(cfg, provider, state, code_challenge(verifier)),
        status_code=302,
        headers={"Cache-Control": "no-store"},
    )
    resp.set_cookie(
        OAUTH_COOKIE,
        nonce,
        max_age=OAUTH_TTL_S,
        httponly=True,
        samesite="lax",
        secure=cfg.secure_cookies,
        path="/api/auth",
    )
    return resp


@router.get("/api/auth/callback/{provider}")
def callback(request: Request, provider: str) -> RedirectResponse:
    cfg = _require_provider_and_limit(request, provider)
    store = request.app.state.auth_store
    params = request.query_params
    state = params.get("state")

    def fail_redirect(reason: str) -> RedirectResponse:
        resp = RedirectResponse(f"/?auth_error={reason}", status_code=302, headers={"Cache-Control": "no-store"})
        _clear_cookie(resp, OAUTH_COOKIE, path="/api/auth", secure=cfg.secure_cookies)
        return resp

    if params.get("error"):
        if state:
            store.take_oauth_state(sha256(state))
        return fail_redirect("cancelled")

    code = params.get("code")
    nonce = request.cookies.get(OAUTH_COOKIE)
    if not code or not state:
        if state:
            store.take_oauth_state(sha256(state))
        return fail_redirect("failed")

    row = store.take_oauth_state(sha256(state))
    if row is None or row.provider != provider or not nonce or not hmac.compare_digest(row.nonce_hash, sha256(nonce)):
        return fail_redirect("failed")

    try:
        http = request.app.state.oauth_http
        if provider == "github":
            provider_user_id, display_name = _exchange_github(http, cfg, code, row.code_verifier)
        else:
            provider_user_id, display_name = _exchange_google(http, cfg, code, row.code_verifier)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as err:
        logger.warning("OAuth callback failed for %s: %s", provider, err)
        return fail_redirect("failed")

    user = store.upsert_user(provider, provider_user_id, display_name)
    token = new_secret()
    csrf = new_secret()
    store.create_session(sha256(token), user.id, csrf, ttl_s=SESSION_TTL_S)
    resp = RedirectResponse("/", status_code=302, headers={"Cache-Control": "no-store"})
    _clear_cookie(resp, OAUTH_COOKIE, path="/api/auth", secure=cfg.secure_cookies)
    resp.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL_S,
        httponly=True,
        samesite="lax",
        secure=cfg.secure_cookies,
        path="/",
    )
    return resp


def _require_live() -> None:
    if not live_runs():
        raise HTTPException(403, FORBIDDEN)


@router.post("/api/auth/logout", dependencies=[Depends(_require_live)])
def logout(request: Request, session=Depends(require_csrf)) -> JSONResponse:
    cfg = load_oauth_config(os.environ)
    request.app.state.auth_store.delete_session(session.token_hash)
    resp = JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})
    _clear_cookie(resp, SESSION_COOKIE, path="/", secure=cfg.secure_cookies)
    return resp
