"""Session cookies, CSRF and Origin checks, daily run limits, and UTC day helpers."""
import hashlib
import hmac
import logging
import os
import secrets
from datetime import UTC, date, datetime, timedelta

from fastapi import Depends, HTTPException, Request

from .store import Session

logger = logging.getLogger(__name__)

SESSION_COOKIE = "cs_session"
OAUTH_COOKIE = "cs_oauth"
SESSION_TTL_S = 1_209_600  # 14 days
OAUTH_TTL_S = 600  # 10 minutes
DEFAULT_USER_DAILY_RUNS = 10
DEFAULT_GLOBAL_DAILY_RUNS = 100

FORBIDDEN = "Live runs are paused right now. Watch a replay of a real run instead."
SIGN_IN_REQUIRED = "Sign in with GitHub or Google to run live fixes."
CSRF_FAILED = "Your session check failed. Reload the page and try again."


def live_runs() -> bool:
    return os.environ.get("LIVE_RUNS") == "1"


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def sha256(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def _parse_limit(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        parsed = int(raw)
    except ValueError:
        logger.warning("invalid %s=%r; using default %d", name, raw, default)
        return default
    if parsed <= 0:
        logger.warning("non-positive %s=%r; using default %d", name, raw, default)
        return default
    return parsed


def limits() -> tuple[int, int]:
    """Return (user_daily_runs, global_daily_runs) from env, falling back to defaults on invalid values."""
    return (
        _parse_limit("USER_DAILY_RUNS", DEFAULT_USER_DAILY_RUNS),
        _parse_limit("GLOBAL_DAILY_RUNS", DEFAULT_GLOBAL_DAILY_RUNS),
    )


def utc_today() -> date:
    return datetime.now(UTC).date()


def next_reset_iso(today: date | None = None) -> str:
    tomorrow = (today or utc_today()) + timedelta(days=1)
    return f"{tomorrow.isoformat()}T00:00:00Z"


def current_session(request: Request) -> Session | None:
    """Return the active Session for the request cookie, or None if live runs are off or session is missing/expired."""
    if not live_runs():
        return None
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return request.app.state.auth_store.get_session(sha256(token))


def require_session(request: Request) -> Session:
    """FastAPI dependency requiring a signed-in user session (401 otherwise). Plain def runs in threadpool."""
    session = current_session(request)
    if session is None:
        raise HTTPException(401, SIGN_IN_REQUIRED)
    return session


def require_csrf(request: Request, session: Session = Depends(require_session)) -> Session:
    """Verify X-CSRF-Token and Origin (when present) on authenticated state-changing requests."""
    token = request.headers.get("x-csrf-token", "")
    if not token or not hmac.compare_digest(token.encode("utf-8"), session.csrf_token.encode("utf-8")):
        raise HTTPException(403, CSRF_FAILED)
    origin = request.headers.get("origin")
    if origin is not None:
        public_origin = os.environ.get("PUBLIC_ORIGIN", "").strip().rstrip("/")
        expected = public_origin or f"{request.url.scheme}://{request.url.netloc}"
        if origin != expected:
            raise HTTPException(403, CSRF_FAILED)
    return session
