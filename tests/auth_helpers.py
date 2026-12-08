"""Test-only helper for creating an authenticated TestClient session without bypassing OAuth in src/."""
from fastapi.testclient import TestClient

from circuit_sketcher.api.auth import new_secret, sha256
from circuit_sketcher.api.session import SESSION_COOKIE
from circuit_sketcher.api.store import AuthStore, User


def sign_in(
    client: TestClient,
    store: AuthStore,
    name: str = "alice",
    provider: str = "github",
    provider_user_id: str | None = None,
) -> tuple[User, str]:
    """Insert a user and session in `store` and attach `cs_session` on `client`."""
    user = store.upsert_user(provider, provider_user_id or name, name)
    token = new_secret()
    csrf = new_secret()
    store.create_session(sha256(token), user.id, csrf)
    client.cookies.set(SESSION_COOKIE, token)
    return user, csrf
