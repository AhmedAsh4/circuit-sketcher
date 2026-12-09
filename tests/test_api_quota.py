"""Daily per-user and global quota enforcement tests on /api/threads*."""
import json

from fastapi.testclient import TestClient

from circuit_sketcher.api import app as app_module
from circuit_sketcher.api.limits import RateLimiter
from circuit_sketcher.api.store import InMemoryAuthStore
from tests.auth_helpers import sign_in
from tests.fakes import proposal_message

LED_FAULT = "circuitjs/led_no_resistor.xml"


def _make_client(monkeypatch, make_lab, *, name="alice", uid=None, store=None):
    monkeypatch.setenv("LIVE_RUNS", "1")
    monkeypatch.setattr(app_module, "SIM", None)
    if store is None:
        store = InMemoryAuthStore()
        monkeypatch.setitem(app_module.app.state._state, "auth_store", store)
        monkeypatch.setitem(app_module.app.state._state, "limiter", RateLimiter())
        monkeypatch.setitem(app_module.app.state._state, "lab", make_lab(responses=[proposal_message()] * 6))
    c = TestClient(app_module.app)
    user, csrf = sign_in(c, store, name=name, provider_user_id=uid or name)
    c.headers["X-CSRF-Token"] = csrf
    return c, user, store


def _events(resp) -> list[tuple[str, dict]]:
    out = []
    for block in resp.text.split("\n\n"):
        if block.strip():
            lines = dict(line.split(": ", 1) for line in block.split("\n"))
            out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_user_daily_limit_blocks_third_run_and_frees_lease(monkeypatch, make_lab, fixture_text):
    monkeypatch.setenv("USER_DAILY_RUNS", "2")
    monkeypatch.setenv("GLOBAL_DAILY_RUNS", "100")
    c, user, store = _make_client(monkeypatch, make_lab)
    xml = fixture_text(LED_FAULT)

    for _ in range(2):
        tid = c.post("/api/threads").json()["thread_id"]
        assert c.post(f"/api/threads/{tid}/runs", json={"circuitjs": xml, "request": "fix"}).status_code == 200

    tid3 = c.post("/api/threads").json()["thread_id"]
    r3 = c.post(f"/api/threads/{tid3}/runs", json={"circuitjs": xml, "request": "fix"})
    assert r3.status_code == 429
    assert r3.json() == {"detail": "You have used all 2 live fixes for today. Quota resets at 00:00 UTC."}
    assert store.acquire_lease(tid3, user.id, "check-free", ttl_s=10) is True

    me = c.get("/api/auth/me").json()
    assert me["quota"]["used"] == 2
    assert me["quota"]["limit"] == 2
    assert me["quota"]["remaining"] == 0
    assert me["quota"]["global_exhausted"] is False


def test_global_daily_limit_across_users_and_resume_stays_free(monkeypatch, make_lab, fixture_text):
    monkeypatch.setenv("USER_DAILY_RUNS", "5")
    monkeypatch.setenv("GLOBAL_DAILY_RUNS", "2")
    alice, _, store = _make_client(monkeypatch, make_lab, name="alice", uid="a1")
    bob, _, _ = _make_client(monkeypatch, make_lab, name="bob", uid="b1", store=store)
    xml = fixture_text(LED_FAULT)

    tid_a = alice.post("/api/threads").json()["thread_id"]
    assert alice.post(f"/api/threads/{tid_a}/runs", json={"circuitjs": xml, "request": "fix"}).status_code == 200

    tid_b1 = bob.post("/api/threads").json()["thread_id"]
    assert bob.post(f"/api/threads/{tid_b1}/runs", json={"circuitjs": xml, "request": "fix"}).status_code == 200

    tid_b2 = bob.post("/api/threads").json()["thread_id"]
    blocked = bob.post(f"/api/threads/{tid_b2}/runs", json={"circuitjs": xml, "request": "fix"})
    assert blocked.status_code == 429
    assert blocked.json() == {
        "detail": "Daily live-fix capacity has been reached for today. Try again after 00:00 UTC, or watch a replay."
    }

    me_b = bob.get("/api/auth/me").json()
    assert me_b["quota"]["used"] == 1
    assert me_b["quota"]["global_exhausted"] is True

    res = bob.post(f"/api/threads/{tid_b1}/resume", json={"type": "approve"})
    assert res.status_code == 200
    assert _events(res)[-1][0] == "done"
    assert bob.get("/api/auth/me").json()["quota"]["used"] == 1


def test_refused_run_charges_nothing_but_stream_failure_stays_charged(monkeypatch, make_lab, fixture_text):
    monkeypatch.setenv("USER_DAILY_RUNS", "3")
    monkeypatch.setenv("GLOBAL_DAILY_RUNS", "10")
    c, _, _ = _make_client(monkeypatch, make_lab)
    xml = fixture_text(LED_FAULT)

    tid = c.post("/api/threads").json()["thread_id"]
    assert c.post(f"/api/threads/{tid}/runs", json={"circuitjs": xml, "request": "fix"}).status_code == 200
    assert c.get("/api/auth/me").json()["quota"]["used"] == 1

    assert c.post(f"/api/threads/{tid}/runs", json={"circuitjs": xml, "request": "fix"}).status_code == 409
    assert c.get("/api/auth/me").json()["quota"]["used"] == 1

    lab = app_module.app.state.lab
    monkeypatch.setattr(lab, "stream", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    tid2 = c.post("/api/threads").json()["thread_id"]
    r2 = c.post(f"/api/threads/{tid2}/runs", json={"circuitjs": xml, "request": "fix"})
    assert r2.status_code == 200
    assert _events(r2)[-1] == ("error", {"detail": "Something went wrong on our side. Try again."})
    assert c.get("/api/auth/me").json()["quota"]["used"] == 2
