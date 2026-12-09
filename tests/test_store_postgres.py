"""Postgres-only auth store durability and concurrency tests."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from circuit_sketcher.api.store import PostgresAuthStore, setup_store
from circuit_sketcher.graph.checkpoint import open_pool

DATABASE_URL = os.environ.get("DATABASE_URL", "")

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(not DATABASE_URL, reason="DATABASE_URL is not set"),
]


@pytest.fixture
def pg_pool():
    setup_store(DATABASE_URL)
    with open_pool(DATABASE_URL) as pool:
        with pool.connection() as conn:
            conn.execute("TRUNCATE users, oauth_states, sessions, threads, daily_runs CASCADE")
        yield pool


def test_setup_store_is_idempotent():
    setup_store(DATABASE_URL)
    setup_store(DATABASE_URL)


def test_store_data_survives_pool_restart():
    setup_store(DATABASE_URL)
    with open_pool(DATABASE_URL) as pool:
        with pool.connection() as conn:
            conn.execute("TRUNCATE users, oauth_states, sessions, threads, daily_runs CASCADE")
        store = PostgresAuthStore(pool)
        user = store.upsert_user("github", "restart-u1", "alice")
        store.create_session(b"restart-tok", user.id, "csrf-r", ttl_s=600)
        tid = "b" * 32
        store.create_thread(tid, user.id)
        assert store.reserve_run(user.id, date(2026, 12, 9), user_limit=5, global_limit=10) == "ok"

    with open_pool(DATABASE_URL) as pool:
        store = PostgresAuthStore(pool)
        sess = store.get_session(b"restart-tok")
        assert sess is not None and sess.user == user
        assert store.owns_thread(tid, user.id) is True
        assert store.usage(user.id, date(2026, 12, 9)).used == 1


def test_concurrent_user_quota_race(pg_pool):
    store = PostgresAuthStore(pg_pool)
    user = store.upsert_user("github", "race-u1", "alice")
    day = date(2026, 12, 9)

    with ThreadPoolExecutor(max_workers=20) as ex:
        results = list(ex.map(lambda _: store.reserve_run(user.id, day, user_limit=5, global_limit=100), range(20)))

    assert results.count("ok") == 5
    assert results.count("user") == 15
    assert store.usage(user.id, day).used == 5


def test_concurrent_global_quota_race(pg_pool):
    store = PostgresAuthStore(pg_pool)
    users = [store.upsert_user("github", f"race-g-{i}", f"u{i}") for i in range(20)]
    day = date(2026, 12, 9)

    with ThreadPoolExecutor(max_workers=20) as ex:
        results = list(ex.map(lambda u: store.reserve_run(u.id, day, user_limit=5, global_limit=5), users))

    assert results.count("ok") == 5
    assert results.count("global") == 15
    assert store.usage(users[0].id, day).global_used == 5


def test_concurrent_lease_race(pg_pool):
    store = PostgresAuthStore(pg_pool)
    user = store.upsert_user("github", "race-lease", "alice")
    tid = "c" * 32
    store.create_thread(tid, user.id)

    with ThreadPoolExecutor(max_workers=10) as ex:
        results = list(ex.map(lambda i: store.acquire_lease(tid, user.id, f"run-{i}", ttl_s=60), range(10)))

    assert results.count(True) == 1
    assert results.count(False) == 9


def test_api_runs_enforces_postgres_quota_and_releases_lease(monkeypatch, pg_pool, make_lab, fixture_text):
    from fastapi.testclient import TestClient

    from circuit_sketcher.api import app as app_module
    from circuit_sketcher.api.limits import RateLimiter
    from tests.auth_helpers import sign_in

    monkeypatch.setenv("LIVE_RUNS", "1")
    monkeypatch.setenv("USER_DAILY_RUNS", "1")
    monkeypatch.setenv("GLOBAL_DAILY_RUNS", "10")
    monkeypatch.setattr(app_module, "SIM", None)
    store = PostgresAuthStore(pg_pool)
    monkeypatch.setitem(app_module.app.state._state, "auth_store", store)
    monkeypatch.setitem(app_module.app.state._state, "limiter", RateLimiter())
    monkeypatch.setitem(app_module.app.state._state, "lab", make_lab())
    client = TestClient(app_module.app)
    user, csrf = sign_in(client, store, name="pg-alice", provider_user_id="pg-a1")
    client.headers["X-CSRF-Token"] = csrf
    xml = fixture_text("circuitjs/led_no_resistor.xml")

    tid1 = client.post("/api/threads").json()["thread_id"]
    r1 = client.post(f"/api/threads/{tid1}/runs", json={"circuitjs": xml, "request": "fix"})
    assert r1.status_code == 200
    assert "event: approval" in r1.text

    tid2 = client.post("/api/threads").json()["thread_id"]
    r2 = client.post(f"/api/threads/{tid2}/runs", json={"circuitjs": xml, "request": "fix"})
    assert r2.status_code == 429
    assert store.acquire_lease(tid2, user.id, "probe", ttl_s=10) is True
