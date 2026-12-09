"""Auth, session, thread ownership, lease, and daily quota store (in-memory and Postgres).

Run `python -m circuit_sketcher.api.store setup` once (deploy does) to create the tables.
"""
import os
import sys
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID

from psycopg_pool import ConnectionPool

from circuit_sketcher.graph.checkpoint import open_pool

_USAGE = "usage: python -m circuit_sketcher.api.store setup"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('github', 'google')),
    provider_user_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (provider, provider_user_id)
);
CREATE TABLE IF NOT EXISTS oauth_states (
    state_hash BYTEA PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('github', 'google')),
    code_verifier TEXT NOT NULL,
    nonce_hash BYTEA NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS oauth_states_expires_at_idx ON oauth_states (expires_at);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash BYTEA PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf_token TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user_id_idx ON sessions (user_id);
CREATE INDEX IF NOT EXISTS sessions_expires_at_idx ON sessions (expires_at);
CREATE TABLE IF NOT EXISTS threads (
    thread_id TEXT PRIMARY KEY,
    owner_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    active_run_id TEXT NULL,
    lease_expires_at TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS threads_owner_id_idx ON threads (owner_id);
CREATE TABLE IF NOT EXISTS daily_runs (
    day_utc DATE NOT NULL,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    run_count INTEGER NOT NULL CHECK (run_count >= 0),
    PRIMARY KEY (day_utc, user_id)
);
"""


@dataclass(frozen=True)
class User:
    id: UUID
    provider: str
    provider_user_id: str
    display_name: str


@dataclass(frozen=True)
class OAuthState:
    provider: str
    code_verifier: str
    nonce_hash: bytes
    expires_at: datetime


@dataclass(frozen=True)
class Session:
    token_hash: bytes
    user: User
    csrf_token: str
    expires_at: datetime


@dataclass(frozen=True)
class Usage:
    used: int
    global_used: int


class AuthStore(Protocol):
    def put_oauth_state(
        self, state_hash: bytes, provider: str, code_verifier: str, nonce_hash: bytes, ttl_s: int = 600
    ) -> None: ...

    def take_oauth_state(self, state_hash: bytes) -> OAuthState | None: ...

    def prune_expired(self) -> None: ...

    def upsert_user(self, provider: str, provider_user_id: str, display_name: str) -> User: ...

    def create_session(self, token_hash: bytes, user_id: UUID, csrf_token: str, ttl_s: int = 1_209_600) -> None: ...

    def get_session(self, token_hash: bytes) -> Session | None: ...

    def delete_session(self, token_hash: bytes) -> None: ...

    def create_thread(self, thread_id: str, owner_id: UUID) -> None: ...

    def owns_thread(self, thread_id: str, owner_id: UUID) -> bool: ...

    def acquire_lease(self, thread_id: str, owner_id: UUID, run_id: str, ttl_s: int = 300) -> bool: ...

    def release_lease(self, thread_id: str, run_id: str) -> None: ...

    def reserve_run(
        self, user_id: UUID, day: date, user_limit: int, global_limit: int
    ) -> Literal["ok", "user", "global"]: ...

    def usage(self, user_id: UUID, day: date) -> Usage: ...


def _clean_name(provider: str, display_name: str) -> str:
    return display_name.strip()[:64] or f"{provider} user"


@dataclass
class _ThreadRow:
    owner_id: UUID
    active_run_id: str | None = None
    lease_expires_at: datetime | None = None


class InMemoryAuthStore:
    """Thread-safe in-memory AuthStore for DB-free tests and local dev."""

    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._states: dict[bytes, OAuthState] = {}
        self._users: dict[UUID, User] = {}
        self._by_provider: dict[tuple[str, str], UUID] = {}
        self._sessions: dict[bytes, tuple[UUID, str, datetime]] = {}
        self._threads: dict[str, _ThreadRow] = {}
        self._daily: dict[tuple[date, UUID], int] = {}

    def put_oauth_state(
        self, state_hash: bytes, provider: str, code_verifier: str, nonce_hash: bytes, ttl_s: int = 600
    ) -> None:
        with self._lock:
            expires_at = self._clock() + timedelta(seconds=ttl_s)
            self._states[bytes(state_hash)] = OAuthState(
                provider=provider,
                code_verifier=code_verifier,
                nonce_hash=bytes(nonce_hash),
                expires_at=expires_at,
            )

    def take_oauth_state(self, state_hash: bytes) -> OAuthState | None:
        with self._lock:
            row = self._states.pop(bytes(state_hash), None)
            if row is None or row.expires_at <= self._clock():
                return None
            return row

    def prune_expired(self) -> None:
        with self._lock:
            now = self._clock()
            self._states = {k: v for k, v in self._states.items() if v.expires_at > now}
            self._sessions = {k: v for k, v in self._sessions.items() if v[2] > now}

    def upsert_user(self, provider: str, provider_user_id: str, display_name: str) -> User:
        name = _clean_name(provider, display_name)
        key = (provider, provider_user_id)
        with self._lock:
            uid = self._by_provider.get(key)
            if uid is None:
                uid = uuid.uuid4()
                self._by_provider[key] = uid
            user = User(id=uid, provider=provider, provider_user_id=provider_user_id, display_name=name)
            self._users[uid] = user
            return user

    def create_session(self, token_hash: bytes, user_id: UUID, csrf_token: str, ttl_s: int = 1_209_600) -> None:
        with self._lock:
            expires_at = self._clock() + timedelta(seconds=ttl_s)
            self._sessions[bytes(token_hash)] = (user_id, csrf_token, expires_at)

    def get_session(self, token_hash: bytes) -> Session | None:
        key = bytes(token_hash)
        with self._lock:
            row = self._sessions.get(key)
            if row is None or row[2] <= self._clock():
                return None
            user_id, csrf_token, expires_at = row
            user = self._users.get(user_id)
            if user is None:
                return None
            return Session(token_hash=key, user=user, csrf_token=csrf_token, expires_at=expires_at)

    def delete_session(self, token_hash: bytes) -> None:
        with self._lock:
            self._sessions.pop(bytes(token_hash), None)

    def create_thread(self, thread_id: str, owner_id: UUID) -> None:
        with self._lock:
            self._threads[thread_id] = _ThreadRow(owner_id=owner_id)

    def owns_thread(self, thread_id: str, owner_id: UUID) -> bool:
        with self._lock:
            row = self._threads.get(thread_id)
            return row is not None and row.owner_id == owner_id

    def acquire_lease(self, thread_id: str, owner_id: UUID, run_id: str, ttl_s: int = 300) -> bool:
        with self._lock:
            now = self._clock()
            row = self._threads.get(thread_id)
            if row is None or row.owner_id != owner_id:
                return False
            if row.active_run_id is not None and (row.lease_expires_at is None or row.lease_expires_at > now):
                return False
            row.active_run_id = run_id
            row.lease_expires_at = now + timedelta(seconds=ttl_s)
            return True

    def release_lease(self, thread_id: str, run_id: str) -> None:
        with self._lock:
            row = self._threads.get(thread_id)
            if row is not None and row.active_run_id == run_id:
                row.active_run_id = None
                row.lease_expires_at = None

    def reserve_run(
        self, user_id: UUID, day: date, user_limit: int, global_limit: int
    ) -> Literal["ok", "user", "global"]:
        with self._lock:
            mine = self._daily.get((day, user_id), 0)
            if mine >= user_limit:
                return "user"
            total = sum(count for (d, _), count in self._daily.items() if d == day)
            if total >= global_limit:
                return "global"
            self._daily[(day, user_id)] = mine + 1
            return "ok"

    def usage(self, user_id: UUID, day: date) -> Usage:
        with self._lock:
            mine = self._daily.get((day, user_id), 0)
            total = sum(count for (d, _), count in self._daily.items() if d == day)
            return Usage(used=mine, global_used=total)


class PostgresAuthStore:
    """Postgres-backed AuthStore sharing a ConnectionPool with PostgresSaver."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def put_oauth_state(
        self, state_hash: bytes, provider: str, code_verifier: str, nonce_hash: bytes, ttl_s: int = 600
    ) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO oauth_states (state_hash, provider, code_verifier, nonce_hash, expires_at) "
                "VALUES (%s, %s, %s, %s, now() + make_interval(secs => %s)) "
                "ON CONFLICT (state_hash) DO UPDATE SET "
                "provider = EXCLUDED.provider, code_verifier = EXCLUDED.code_verifier, "
                "nonce_hash = EXCLUDED.nonce_hash, expires_at = EXCLUDED.expires_at",
                (bytes(state_hash), provider, code_verifier, bytes(nonce_hash), ttl_s),
            )

    def take_oauth_state(self, state_hash: bytes) -> OAuthState | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "DELETE FROM oauth_states WHERE state_hash = %s "
                "RETURNING provider, code_verifier, nonce_hash, expires_at, (expires_at > now()) AS valid",
                (bytes(state_hash),),
            ).fetchone()
        if row is None or not row["valid"]:
            return None
        return OAuthState(
            provider=row["provider"],
            code_verifier=row["code_verifier"],
            nonce_hash=bytes(row["nonce_hash"]),
            expires_at=row["expires_at"],
        )

    def prune_expired(self) -> None:
        with self._pool.connection() as conn:
            conn.execute("DELETE FROM oauth_states WHERE expires_at <= now()")
            conn.execute("DELETE FROM sessions WHERE expires_at <= now()")

    def upsert_user(self, provider: str, provider_user_id: str, display_name: str) -> User:
        name = _clean_name(provider, display_name)
        with self._pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO users (id, provider, provider_user_id, display_name) "
                "VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (provider, provider_user_id) DO UPDATE "
                "SET display_name = EXCLUDED.display_name "
                "RETURNING id, provider, provider_user_id, display_name",
                (uuid.uuid4(), provider, provider_user_id, name),
            ).fetchone()
        return User(
            id=row["id"],
            provider=row["provider"],
            provider_user_id=row["provider_user_id"],
            display_name=row["display_name"],
        )

    def create_session(self, token_hash: bytes, user_id: UUID, csrf_token: str, ttl_s: int = 1_209_600) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, csrf_token, expires_at) "
                "VALUES (%s, %s, %s, now() + make_interval(secs => %s))",
                (bytes(token_hash), user_id, csrf_token, ttl_s),
            )

    def get_session(self, token_hash: bytes) -> Session | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT s.token_hash, s.csrf_token, s.expires_at, "
                "u.id, u.provider, u.provider_user_id, u.display_name "
                "FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.token_hash = %s AND s.expires_at > now()",
                (bytes(token_hash),),
            ).fetchone()
        if row is None:
            return None
        user = User(
            id=row["id"],
            provider=row["provider"],
            provider_user_id=row["provider_user_id"],
            display_name=row["display_name"],
        )
        return Session(
            token_hash=bytes(row["token_hash"]),
            user=user,
            csrf_token=row["csrf_token"],
            expires_at=row["expires_at"],
        )

    def delete_session(self, token_hash: bytes) -> None:
        with self._pool.connection() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (bytes(token_hash),))

    def create_thread(self, thread_id: str, owner_id: UUID) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO threads (thread_id, owner_id) VALUES (%s, %s)",
                (thread_id, owner_id),
            )

    def owns_thread(self, thread_id: str, owner_id: UUID) -> bool:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM threads WHERE thread_id = %s AND owner_id = %s",
                (thread_id, owner_id),
            ).fetchone()
        return row is not None

    def acquire_lease(self, thread_id: str, owner_id: UUID, run_id: str, ttl_s: int = 300) -> bool:
        with self._pool.connection() as conn:
            cur = conn.execute(
                "UPDATE threads "
                "SET active_run_id = %s, lease_expires_at = now() + make_interval(secs => %s) "
                "WHERE thread_id = %s AND owner_id = %s "
                "AND (active_run_id IS NULL OR lease_expires_at < now())",
                (run_id, ttl_s, thread_id, owner_id),
            )
            return cur.rowcount == 1

    def release_lease(self, thread_id: str, run_id: str) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "UPDATE threads SET active_run_id = NULL, lease_expires_at = NULL "
                "WHERE thread_id = %s AND active_run_id = %s",
                (thread_id, run_id),
            )

    def reserve_run(
        self, user_id: UUID, day: date, user_limit: int, global_limit: int
    ) -> Literal["ok", "user", "global"]:
        with self._pool.connection() as conn, conn.transaction():
            # Serialize quota check + increment per UTC day so concurrent bursts cannot overshoot.
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('daily_runs:' || %s))", (day.isoformat(),))
            row = conn.execute(
                "SELECT COALESCE(SUM(run_count), 0) AS global_used, "
                "COALESCE(SUM(run_count) FILTER (WHERE user_id = %s), 0) AS user_used "
                "FROM daily_runs WHERE day_utc = %s",
                (user_id, day),
            ).fetchone()
            if int(row["user_used"]) >= user_limit:
                return "user"
            if int(row["global_used"]) >= global_limit:
                return "global"
            conn.execute(
                "INSERT INTO daily_runs (day_utc, user_id, run_count) VALUES (%s, %s, 1) "
                "ON CONFLICT (day_utc, user_id) DO UPDATE SET run_count = daily_runs.run_count + 1",
                (day, user_id),
            )
            return "ok"

    def usage(self, user_id: UUID, day: date) -> Usage:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(run_count), 0) AS global_used, "
                "COALESCE(SUM(run_count) FILTER (WHERE user_id = %s), 0) AS user_used "
                "FROM daily_runs WHERE day_utc = %s",
                (user_id, day),
            ).fetchone()
        return Usage(used=int(row["user_used"]), global_used=int(row["global_used"]))


def setup_store(database_url: str) -> None:
    """Create the auth, session, thread, and quota tables. Safe to run any number of times."""
    with open_pool(database_url) as pool, pool.connection() as conn:
        conn.execute(SCHEMA_SQL)


def main(argv: list[str]) -> int:
    if argv != ["setup"]:
        print(_USAGE, file=sys.stderr)
        return 2
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        print("DATABASE_URL is not set; cannot set up the auth store.", file=sys.stderr)
        return 1
    setup_store(url)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
