"""Contract tests for AuthStore across InMemoryAuthStore and PostgresAuthStore."""
import os
import time
from datetime import UTC, date, datetime, timedelta

import pytest

from circuit_sketcher.api.store import InMemoryAuthStore, PostgresAuthStore, setup_store
from circuit_sketcher.graph.checkpoint import open_pool

DATABASE_URL = os.environ.get("DATABASE_URL", "")


class _Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: int) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.postgres)])
def store_env(request):
    clock = _Clock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    if request.param == "memory":
        yield InMemoryAuthStore(clock=clock), clock
        return
    if not DATABASE_URL:
        pytest.skip("DATABASE_URL is not set")
    setup_store(DATABASE_URL)
    with open_pool(DATABASE_URL) as pool:
        with pool.connection() as conn:
            conn.execute("TRUNCATE users, oauth_states, sessions, threads, daily_runs CASCADE")
        yield PostgresAuthStore(pool), None


@pytest.fixture
def store(store_env):
    return store_env[0]


def test_oauth_state_round_trip_and_single_use(store):
    store.put_oauth_state(b"s1", "github", "verifier-1", b"nonce-1", ttl_s=600)
    got = store.take_oauth_state(b"s1")
    assert got is not None
    assert got.provider == "github"
    assert got.code_verifier == "verifier-1"
    assert got.nonce_hash == b"nonce-1"
    assert store.take_oauth_state(b"s1") is None


def test_expired_oauth_state_returns_none(store_env):
    store, clock = store_env
    if clock is None:
        store.put_oauth_state(b"s-exp", "google", "ver", b"nonce", ttl_s=1)
        time.sleep(1.2)
    else:
        store.put_oauth_state(b"s-exp", "google", "ver", b"nonce", ttl_s=60)
        clock.advance(seconds=61)
    assert store.take_oauth_state(b"s-exp") is None


def test_upsert_user_keeps_one_row_and_trims_display_name(store):
    long_name = "  " + ("a" * 100) + "  "
    first = store.upsert_user("github", "42", long_name)
    assert len(first.display_name) == 64
    assert first.display_name == "a" * 64
    second = store.upsert_user("github", "42", "  alice  ")
    assert second.id == first.id
    assert second.display_name == "alice"
    other = store.upsert_user("google", "42", "bob")
    assert other.id != first.id


def test_session_round_trip_expiry_and_delete(store_env):
    store, clock = store_env
    user = store.upsert_user("github", "u1", "alice")
    if clock is None:
        store.create_session(b"tok-exp", user.id, "csrf-1", ttl_s=1)
        time.sleep(1.2)
    else:
        store.create_session(b"tok-exp", user.id, "csrf-1", ttl_s=60)
        clock.advance(seconds=61)
    assert store.get_session(b"tok-exp") is None

    store.create_session(b"tok-live", user.id, "csrf-2", ttl_s=600)
    sess = store.get_session(b"tok-live")
    assert sess is not None
    assert sess.user == user
    assert sess.csrf_token == "csrf-2"

    store.delete_session(b"tok-live")
    assert store.get_session(b"tok-live") is None


def test_prune_expired_removes_stale_rows(store_env):
    store, clock = store_env
    user = store.upsert_user("github", "u1", "alice")
    if clock is None:
        store.put_oauth_state(b"old-st", "github", "v", b"n", ttl_s=1)
        store.create_session(b"old-sess", user.id, "c", ttl_s=1)
        store.create_session(b"new-sess", user.id, "c2", ttl_s=600)
        time.sleep(1.2)
    else:
        store.put_oauth_state(b"old-st", "github", "v", b"n", ttl_s=10)
        store.create_session(b"old-sess", user.id, "c", ttl_s=10)
        store.create_session(b"new-sess", user.id, "c2", ttl_s=600)
        clock.advance(seconds=20)
    store.prune_expired()
    assert store.take_oauth_state(b"old-st") is None
    assert store.get_session(b"old-sess") is None
    assert store.get_session(b"new-sess") is not None


def test_thread_ownership_and_lease_lifecycle(store_env):
    store, clock = store_env
    alice = store.upsert_user("github", "a1", "alice")
    bob = store.upsert_user("github", "b1", "bob")
    tid = "a" * 32
    assert store.owns_thread(tid, alice.id) is False
    store.create_thread(tid, alice.id)
    assert store.owns_thread(tid, alice.id) is True
    assert store.owns_thread(tid, bob.id) is False

    # Wrong owner cannot take the lease.
    assert store.acquire_lease(tid, bob.id, "run-x", ttl_s=60) is False

    # Taken once; second acquire fails; wrong run_id cannot release; owner run_id releases.
    assert store.acquire_lease(tid, alice.id, "run-1", ttl_s=60) is True
    assert store.acquire_lease(tid, alice.id, "run-2", ttl_s=60) is False
    store.release_lease(tid, "wrong-run")
    assert store.acquire_lease(tid, alice.id, "run-2", ttl_s=60) is False
    store.release_lease(tid, "run-1")
    assert store.acquire_lease(tid, alice.id, "run-2", ttl_s=60) is True
    store.release_lease(tid, "run-2")

    # Lease takeover after expiry.
    if clock is None:
        assert store.acquire_lease(tid, alice.id, "run-exp", ttl_s=1) is True
        time.sleep(1.2)
    else:
        assert store.acquire_lease(tid, alice.id, "run-exp", ttl_s=60) is True
        clock.advance(seconds=61)
    assert store.acquire_lease(tid, alice.id, "run-3", ttl_s=60) is True


def test_reserve_run_caps_and_utc_day_rollover(store):
    alice = store.upsert_user("github", "a1", "alice")
    bob = store.upsert_user("google", "b1", "bob")
    day1 = date(2026, 12, 9)
    day2 = date(2026, 12, 10)

    assert store.reserve_run(alice.id, day1, user_limit=2, global_limit=10) == "ok"
    assert store.reserve_run(alice.id, day1, user_limit=2, global_limit=10) == "ok"
    assert store.reserve_run(alice.id, day1, user_limit=2, global_limit=10) == "user"
    assert store.usage(alice.id, day1).used == 2
    assert store.usage(alice.id, day1).global_used == 2

    # Global limit across two users.
    assert store.reserve_run(bob.id, day1, user_limit=5, global_limit=2) == "global"
    assert store.reserve_run(bob.id, day1, user_limit=5, global_limit=3) == "ok"
    assert store.reserve_run(bob.id, day1, user_limit=5, global_limit=3) == "global"
    assert store.usage(bob.id, day1).used == 1
    assert store.usage(bob.id, day1).global_used == 3

    # New UTC day resets both counters.
    assert store.usage(alice.id, day2).used == 0
    assert store.usage(alice.id, day2).global_used == 0
    assert store.reserve_run(alice.id, day2, user_limit=2, global_limit=2) == "ok"
