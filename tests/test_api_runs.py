"""Streaming run API: SSE events, approval resume, auth, ownership, leases, and the live flag."""
from datetime import UTC, datetime, timedelta
import json
import time

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from circuit_sketcher.api import app as app_module
from circuit_sketcher.api.limits import RateLimiter
from circuit_sketcher.api.runs import _run_config
from circuit_sketcher.api.store import InMemoryAuthStore
from circuit_sketcher.api.sse import sse
from circuit_sketcher.circuitjs.xml_import import MAX_BYTES
from tests.auth_helpers import sign_in
from tests.fakes import ScriptedChatModel, down_sim, proposal_message

LED_FAULT = "circuitjs/led_no_resistor.xml"
LED_OK = "circuitjs/led_ok.xml"
FORBIDDEN = "Live runs are paused right now. Watch a replay of a real run instead."
PAUSED = "This thread is waiting for your approval."


def _install(monkeypatch, lab, *, authed: bool = True, clock=None):
    monkeypatch.setattr(app_module, "SIM", None)
    monkeypatch.setitem(app_module.app.state._state, "limiter", RateLimiter())
    store = InMemoryAuthStore() if clock is None else InMemoryAuthStore(clock=clock)
    monkeypatch.setitem(app_module.app.state._state, "auth_store", store)
    monkeypatch.setitem(app_module.app.state._state, "lab", lab)
    c = TestClient(app_module.app)
    if authed:
        _, csrf = sign_in(c, store)
        c.headers["X-CSRF-Token"] = csrf
    return c


@pytest.fixture
def client(monkeypatch, make_lab):
    monkeypatch.setenv("LIVE_RUNS", "1")
    return _install(monkeypatch, make_lab())


def _events(resp) -> list[tuple[str, dict]]:
    out = []
    for block in resp.text.split("\n\n"):
        if not block.strip():
            continue
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def _thread(client) -> str:
    return client.post("/api/threads").json()["thread_id"]


def _run(client, tid, xml):
    return client.post(f"/api/threads/{tid}/runs", json={"circuitjs": xml, "request": "fix"})


def _resume(client, tid, decision):
    return client.post(f"/api/threads/{tid}/resume", json=decision)


def test_sse_bytes():
    assert sse("node", {"name": "check"}) == b'event: node\ndata: {"name":"check"}\n\n'


def test_run_streams_until_approval(client, fixture_text):
    tid = _thread(client)
    resp = _run(client, tid, fixture_text(LED_FAULT))
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["cache-control"] == "no-store"
    names = [n for n, _ in _events(resp)]
    assert names[0] == "node" and "issues" in names and names[-1] == "approval"
    assert names.index("issues") < len(names) - 1 and "done" not in names
    approval = _events(resp)[-1][1]
    assert approval["proposal"]["ops"] and approval["issues"][0]["code"] == "LED_NO_RESISTOR"


def test_resume_approve_fixes(client, fixture_text):
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    events = _events(_resume(client, tid, {"type": "approve"}))
    names = [n for n, _ in events]
    assert "canvas_update" in names and names[-1] == "done"
    done = events[-1][1]
    assert done["outcome"] == "Fixed and checked by simulation."
    assert done["edits"][-1]["author"] == "quickfix" and done["edits"][-1]["accepted"]


def test_resume_when_not_paused_is_409(client, fixture_text):
    tid = _thread(client)
    assert _resume(client, tid, {"type": "approve"}).status_code == 409
    _run(client, tid, fixture_text(LED_FAULT))
    assert _resume(client, tid, {"type": "approve"}).status_code == 200
    assert _resume(client, tid, {"type": "approve"}).status_code == 409


def test_bad_edit_is_422_and_leaves_the_thread_paused(client, fixture_text):
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    before = client.get(f"/api/threads/{tid}").json()
    resp = _resume(client, tid, {"type": "edit", "ops": [{"op": "remove_component", "component": "R9"}]})
    assert resp.status_code == 422 and "R9" in resp.json()["detail"]
    after = client.get(f"/api/threads/{tid}").json()
    assert after["paused"] is True and after["circuit"] == before["circuit"]


@pytest.mark.parametrize("ops", [[], [{"op": "remove_component", "component": "D1"}] * 7])
def test_edit_op_count_is_bounded(client, fixture_text, ops):
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    assert _resume(client, tid, {"type": "edit", "ops": ops}).status_code == 422


@pytest.mark.parametrize("body", [{"type": "nope"}, {"type": "edit", "ops": [{"op": "zap"}]}, [1]])
def test_bad_decision_shape_is_422(client, fixture_text, body):
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    assert _resume(client, tid, body).status_code == 422
    assert client.get(f"/api/threads/{tid}").json()["paused"] is True


def test_new_run_while_paused_is_409(client, fixture_text):
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    resp = _run(client, tid, fixture_text(LED_FAULT))
    assert resp.status_code == 409 and resp.json() == {"detail": PAUSED}


def test_get_thread_reports_state(client, fixture_text):
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    body = client.get(f"/api/threads/{tid}").json()
    assert body["paused"] is True and body["issues"][0]["code"] == "LED_NO_RESISTOR"
    assert body["circuit"]["components"] and body["edits"][0]["author"] == "user"


def test_unknown_thread_is_404(client):
    assert client.get(f"/api/threads/{'0' * 32}").status_code == 404


@pytest.mark.parametrize("tid", ["../x", "ABC", "0" * 31, "g" * 32])
def test_bad_thread_id_is_404(client, tid):
    assert client.get(f"/api/threads/{tid}").status_code == 404
    assert client.post(f"/api/threads/{tid}/runs", json={"circuitjs": "<cir/>", "request": "fix"}).status_code == 404


def test_run_body_limits(client):
    tid = _thread(client)
    big = client.post(f"/api/threads/{tid}/runs", content=b"x" * (MAX_BYTES + 1))
    assert big.status_code == 413
    assert client.post(f"/api/threads/{tid}/runs", json={"circuitjs": 3}).status_code == 422
    assert client.post(f"/api/threads/{tid}/runs", json={"circuitjs": "<cir/>", "request": "x"}).status_code == 422


def test_deeply_nested_body_is_422_not_500(client, fixture_text):
    deep = b"[" * 100_000 + b"]" * 100_000
    tid = _thread(client)
    assert client.post(f"/api/threads/{tid}/runs", content=deep).status_code == 422
    _run(client, tid, fixture_text(LED_FAULT))
    assert client.post(f"/api/threads/{tid}/resume", content=deep).status_code == 422


def test_without_live_runs_every_thread_route_is_403(monkeypatch, make_lab):
    monkeypatch.delenv("LIVE_RUNS", raising=False)
    for authed in (False, True):
        client = _install(monkeypatch, make_lab(), authed=authed)
        assert client.get("/api/config").json() == {"live_runs": False, "providers": []}
        tid = "0" * 32
        for resp in (client.post("/api/threads"), client.get(f"/api/threads/{tid}"),
                     client.post(f"/api/threads/{tid}/runs", json={}),
                     client.post(f"/api/threads/{tid}/resume", json={"type": "approve"})):
            assert resp.status_code == 403 and resp.json() == {"detail": FORBIDDEN}


def test_anonymous_caller_gets_401_on_every_thread_route(monkeypatch, make_lab):
    monkeypatch.setenv("LIVE_RUNS", "1")
    anon = _install(monkeypatch, make_lab(), authed=False)
    tid = "0" * 32
    for resp in (anon.post("/api/threads"), anon.get(f"/api/threads/{tid}"),
                 anon.post(f"/api/threads/{tid}/runs", json={}),
                 anon.post(f"/api/threads/{tid}/resume", json={"type": "approve"})):
        assert resp.status_code == 401


def test_csrf_and_origin_checks_on_thread_posts(client, fixture_text):
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    saved_csrf = client.headers.pop("X-CSRF-Token")
    try:
        for url, body in (
            ("/api/threads", None),
            (f"/api/threads/{tid}/runs", {"circuitjs": "<cir/>", "request": "fix"}),
            (f"/api/threads/{tid}/resume", {"type": "approve"}),
        ):
            assert client.post(url, json=body).status_code == 403
            assert client.post(url, json=body, headers={"X-CSRF-Token": "wrong"}).status_code == 403
            assert client.post(url, json=body, headers={"X-CSRF-Token": saved_csrf, "Origin": "https://evil.example"}).status_code == 403
    finally:
        client.headers["X-CSRF-Token"] = saved_csrf

    ok_tid = client.post("/api/threads", headers={"Origin": "http://testserver"}).json()["thread_id"]
    assert len(ok_tid) == 32


def test_cross_user_thread_access_returns_404(monkeypatch, make_lab, fixture_text):
    monkeypatch.setenv("LIVE_RUNS", "1")
    alice = _install(monkeypatch, make_lab(), authed=False)
    store = app_module.app.state.auth_store
    _, alice_csrf = sign_in(alice, store, name="alice", provider_user_id="a1")
    alice.headers["X-CSRF-Token"] = alice_csrf
    tid = _thread(alice)
    _run(alice, tid, fixture_text(LED_FAULT))

    bob = TestClient(app_module.app)
    _, bob_csrf = sign_in(bob, store, name="bob", provider_user_id="b1")
    bob.headers["X-CSRF-Token"] = bob_csrf
    missing = bob.get(f"/api/threads/{'0' * 32}")
    for resp in (
        bob.get(f"/api/threads/{tid}"),
        bob.post(f"/api/threads/{tid}/runs", json={"circuitjs": fixture_text(LED_FAULT), "request": "fix"}),
        bob.post(f"/api/threads/{tid}/resume", json={"type": "approve"}),
    ):
        assert resp.status_code == 404
        assert resp.json() == missing.json() == {"detail": "No such thread."}


def test_active_lease_blocks_concurrent_run_and_recovers_on_release_or_expiry(monkeypatch, make_lab, fixture_text):
    class Clock:
        def __init__(self) -> None:
            self.now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

        def __call__(self) -> datetime:
            return self.now

    clock = Clock()
    monkeypatch.setenv("LIVE_RUNS", "1")
    c = _install(monkeypatch, make_lab(responses=[proposal_message()] * 4), authed=False, clock=clock)
    store = app_module.app.state.auth_store
    user, csrf = sign_in(c, store, name="alice", provider_user_id="a1")
    c.headers["X-CSRF-Token"] = csrf
    tid = _thread(c)

    assert store.acquire_lease(tid, user.id, "other-run", ttl_s=300) is True
    assert _run(c, tid, fixture_text(LED_FAULT)).status_code == 409
    assert _resume(c, tid, {"type": "approve"}).status_code == 409

    store.release_lease(tid, "other-run")
    assert _run(c, tid, fixture_text(LED_FAULT)).status_code == 200
    assert _resume(c, tid, {"type": "approve"}).status_code == 200

    assert store.acquire_lease(tid, user.id, "stale-run", ttl_s=300) is True
    clock.now += timedelta(seconds=301)
    r2 = _run(c, tid, fixture_text(LED_FAULT))
    assert r2.status_code == 200
    assert store.acquire_lease(tid, user.id, "after-run", ttl_s=60) is True


def test_payload_413_and_422_happen_before_lease_or_quota(client, fixture_text):
    from circuit_sketcher.api.session import sha256

    tid = _thread(client)
    store = app_module.app.state.auth_store
    sess = store.get_session(sha256(client.cookies["cs_session"]))
    assert sess is not None
    assert client.post(f"/api/threads/{tid}/runs", content=b"x" * (MAX_BYTES + 1)).status_code == 413
    assert client.post(f"/api/threads/{tid}/runs", json={"circuitjs": 3}).status_code == 422
    assert store.usage(sess.user.id, datetime.now(UTC).date()).used == 0
    assert store.acquire_lease(tid, sess.user.id, "probe", ttl_s=10) is True


def test_run_config_hashes_user_id():
    import uuid
    uid = uuid.uuid4()
    cfg = _run_config("0" * 32, uid)
    hashed = cfg["metadata"]["user_id"]
    assert len(hashed) == 16
    assert all(ch in "0123456789abcdef" for ch in hashed)
    assert str(uid) not in hashed


def test_config_reports_live_runs(client):
    assert client.get("/api/config").json() == {"live_runs": True, "providers": []}


def test_explain_text_streams_once(monkeypatch, make_lab, fixture_text):
    monkeypatch.setenv("LIVE_RUNS", "1")
    client = _install(monkeypatch, make_lab(explain=ScriptedChatModel(responses=[AIMessage("hi")])))
    events = _events(_run(client, _thread(client), fixture_text(LED_OK)))
    assert "".join(d["text"] for n, d in events if n == "token") == "Nothing to fix. hi"
    assert events[-1] == ("done", {"outcome": "Nothing to fix.", "edits": events[-1][1]["edits"]})


def test_streamed_explanation_states_an_unverified_outcome(monkeypatch, make_lab, fixture_text):
    monkeypatch.setenv("LIVE_RUNS", "1")
    lab = make_lab(sim=down_sim, explain=ScriptedChatModel(responses=[AIMessage("Fixed!")]))
    client = _install(monkeypatch, lab)
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    events = _events(_resume(client, tid, {"type": "approve"}))
    streamed = "".join(d["text"] for n, d in events if n == "token")
    assert streamed == "Not verified: the simulator is unavailable. Fixed!"
    assert events[-1][1]["outcome"] == "Not verified: the simulator is unavailable."


def test_template_explanation_streams_as_a_token(client, fixture_text):
    events = _events(_run(client, _thread(client), fixture_text(LED_OK)))
    assert [d["text"] for n, d in events if n == "token"] == ["Nothing to fix."]


def test_graph_failure_becomes_error_event(monkeypatch, make_lab, fixture_text, caplog):
    monkeypatch.setenv("LIVE_RUNS", "1")
    lab = make_lab()
    monkeypatch.setattr(lab, "stream", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    client = _install(monkeypatch, lab)
    events = _events(_run(client, _thread(client), fixture_text(LED_FAULT)))
    assert events[-1] == ("error", {"detail": "Something went wrong on our side. Try again."})
    assert "boom" in caplog.text


def _fail_get_state_once(monkeypatch, lab):
    real = lab.get_state
    calls = {"n": 0}

    def flaky(config, *a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database down")
        return real(config, *a, **k)

    monkeypatch.setattr(lab, "get_state", flaky)


def test_state_read_failure_on_run_releases_the_lock(client, fixture_text, monkeypatch, caplog):
    lab = app_module.app.state.lab
    tid = _thread(client)
    _fail_get_state_once(monkeypatch, lab)
    resp = _run(client, tid, fixture_text(LED_FAULT))
    assert resp.status_code == 500 and resp.json() == {"detail": "Something went wrong on our side. Try again."}
    assert "database down" in caplog.text
    resp = _run(client, tid, fixture_text(LED_FAULT))
    assert resp.status_code == 200 and _events(resp)[-1][0] == "approval"


def test_state_read_failure_on_resume_releases_the_lock(client, fixture_text, monkeypatch):
    lab = app_module.app.state.lab
    tid = _thread(client)
    _run(client, tid, fixture_text(LED_FAULT))
    _fail_get_state_once(monkeypatch, lab)
    assert _resume(client, tid, {"type": "approve"}).status_code == 500
    resp = _resume(client, tid, {"type": "approve"})
    assert resp.status_code == 200 and _events(resp)[-1][0] == "done"


def test_disconnect_does_not_stop_the_run(client, fixture_text):
    tid = _thread(client)
    with client.stream("POST", f"/api/threads/{tid}/runs",
                       json={"circuitjs": fixture_text(LED_FAULT), "request": "fix"}) as resp:
        first = next(resp.iter_lines())
        assert first.startswith("event: ")
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if client.get(f"/api/threads/{tid}").json().get("paused"):
            break
        time.sleep(0.05)
    assert client.get(f"/api/threads/{tid}").json()["paused"] is True
