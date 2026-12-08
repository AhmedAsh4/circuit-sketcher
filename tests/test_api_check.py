import json
import time

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from circuit_sketcher.api import app as app_module
from circuit_sketcher.api.replays import REPLAYS_DIR
from circuit_sketcher.circuitjs.xml_import import MAX_BYTES

BILLION_LAUGHS = ('<?xml version="1.0"?><!DOCTYPE cir [<!ENTITY a "aaaaaaaaaa">'
                  '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
                  '<cir>&c;</cir>')


def _client(monkeypatch, trusted):
    monkeypatch.setattr(app_module, "SIM", None)  # unit tests never reach the worker
    app_module.app.state.limiter = app_module.RateLimiter()
    # The deploy runs uvicorn with --proxy-headers --forwarded-allow-ips 127.0.0.1; this is
    # the same middleware. TestClient's peer address is "testclient".
    return TestClient(ProxyHeadersMiddleware(app_module.app, trusted_hosts=trusted))


@pytest.fixture
def client(monkeypatch):
    return _client(monkeypatch, ["127.0.0.1", "testclient"])


def post(client, xml):
    return client.post("/api/check", json={"circuitjs": xml})


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_check_shape(client, fixture_text):
    r = post(client, fixture_text("circuitjs/led_no_resistor.xml"))
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"circuit", "issues", "sim", "measurements"}
    assert body["sim"] == {"ok": False, "error": None}
    assert [i["code"] for i in body["issues"]] == ["LED_NO_RESISTOR"]
    issue = body["issues"][0]
    assert set(issue) >= {"code", "severity", "components", "nodes", "message", "coords"}
    assert all(len(xy) == 2 for xy in issue["coords"])
    assert body["circuit"]["components"]


def test_too_large(client):
    r = client.post("/api/check", content=b"x" * (MAX_BYTES + 1), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_unreadable_circuit(client):
    r = post(client, "<html/>")
    assert r.status_code == 422 and r.json() == {"detail": "not a CircuitJS circuit"}


@pytest.mark.parametrize("body", [b"not json", b"[]", json.dumps({"circuitjs": 5}).encode(), b"{}"])
def test_bad_body(client, body):
    r = client.post("/api/check", content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


_HUGE = "1" + "0" * 400


@pytest.mark.parametrize("element", [
    '<v x="0 0 0 64" f="0" wf="nan" maxv="5"/>',
    '<v x="0 0 0 64" f="0" wf="1e400" maxv="5"/>',
    '<r x="0 0 64 0" f="0" r="inf"/>',
    '<s x="0 0 64 0" f="0" p="nan"/>',
    f'<a x="0 0 {_HUGE} 0" f="0" ma="15" mi="-15"/>',
    f'<r x="0 0 {_HUGE} 0" f="0" r="100"/>',
])
def test_hostile_numbers_are_422(client, element):
    r = post(client, f'<cir f="1">{element}</cir>')
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_rate_limited(client, fixture_text):
    xml = fixture_text("circuitjs/led_ok.xml")
    codes = [post(client, xml).status_code for _ in range(9)]
    assert codes[:8] == [200] * 8 and codes[8] == 429


def test_billion_laughs_is_fast_422(client):
    t = time.monotonic()
    r = post(client, BILLION_LAUGHS)
    assert r.status_code == 422 and time.monotonic() - t < 0.1


def test_limiter_refills():
    limiter = app_module.RateLimiter(rate=4, burst=8)
    assert all(limiter.allow("ip", now=0.0) for _ in range(8))
    assert not limiter.allow("ip", now=0.0)
    assert limiter.allow("ip", now=0.25) and not limiter.allow("ip", now=0.25)
    assert limiter.allow("other", now=0.0)


def _burst(client, xml, ip):
    return [client.post("/api/check", json={"circuitjs": xml}, headers={"X-Forwarded-For": ip}).status_code
            for _ in range(9)]


def test_rate_limit_keys_on_forwarded_client(client, fixture_text):
    # Behind Caddy every request comes from 127.0.0.1, so the limit must key on the forwarded client.
    xml = fixture_text("circuitjs/led_ok.xml")
    expected = [200] * 8 + [429]
    assert _burst(client, xml, "203.0.113.1") == expected
    assert _burst(client, xml, "203.0.113.2") == expected


def test_forwarded_header_from_untrusted_client_is_ignored(monkeypatch, fixture_text):
    untrusted = _client(monkeypatch, ["127.0.0.1"])
    xml = fixture_text("circuitjs/led_ok.xml")
    assert _burst(untrusted, xml, "203.0.113.1") == [200] * 8 + [429]
    assert _burst(untrusted, xml, "203.0.113.2") == [429] * 9  # same peer, same bucket


# --- measurements in /api/check ------------------------------------------------------------

def _led_sim(c):
    """A sim that reports the operating point a 9 V, 470 ohm, red LED circuit settles at."""
    from circuit_sketcher.sim.parse import SimResult
    return SimResult(op={"v(n1)": 9.0, "v(n2)": 2.05, "@d_d1[id]": 0.0148}, ac=None, tran=None)


def _gallery(name):
    from scripts.record_replay import GALLERY_DIR
    return (GALLERY_DIR / f"{name}.xml").read_text(encoding="utf-8")


def test_check_returns_measurements_from_the_sim(client, monkeypatch):
    monkeypatch.setattr(app_module, "SIM", _led_sim)
    body = post(client, _gallery("led_ok")).json()
    assert body["sim"] == {"ok": True, "error": None}
    by_component = {m["component"]: m for m in body["measurements"]}
    assert by_component["D1"] == {"component": "D1", "quantity": "current", "value": 0.0148, "unit": "A", "limit": 0.02}
    assert by_component["R1"]["quantity"] == "power" and by_component["R1"]["limit"] is None


def test_check_measurements_are_empty_when_the_sim_is_off(client):
    assert post(client, _gallery("led_ok")).json()["measurements"] == []


def test_check_measurements_hold_only_what_the_sim_returned(client, monkeypatch):
    from tests.fakes import ok_sim
    monkeypatch.setattr(app_module, "SIM", ok_sim)  # an empty operating point
    assert post(client, _gallery("led_ok")).json()["measurements"] == []


# --- POST /api/preview ---------------------------------------------------------------------

def preview(client, xml, ops):
    return client.post("/api/preview", json={"circuitjs": xml, "ops": ops})


def _replay_ops():
    """(replay name, event index, wire form of every op approved up to that canvas_update)."""
    import json

    from circuit_sketcher.api.replays import REPLAYS_DIR
    from scripts import rerender_replays
    for path in sorted(REPLAYS_DIR.glob("*.json")):
        replay = json.loads(path.read_text(encoding="utf-8"))
        for index, ops in rerender_replays.canvas_ops(replay):
            yield path.stem, replay, index, [op.model_dump(mode="json") for op in ops]


@pytest.mark.parametrize("name", sorted(p.stem for p in REPLAYS_DIR.glob("*.json")))
def test_preview_of_a_replays_approved_ops_is_its_canvas_update(client, name):
    seen = 0
    for stem, replay, index, ops in _replay_ops():
        if stem != name:
            continue
        r = preview(client, _gallery(replay["gallery_id"]), ops)
        assert r.status_code == 200 and set(r.json()) == {"circuitjs"}
        assert r.json()["circuitjs"] == replay["events"][index]["data"]["circuitjs"]
        seen += 1
    assert seen


def test_preview_with_no_ops_is_the_drawing_exported(client):
    from circuit_sketcher.circuitjs.xml_export import export_circuitjs
    from circuit_sketcher.circuitjs.xml_import import import_circuitjs
    xml = _gallery("led_ok")
    assert preview(client, xml, []).json()["circuitjs"] == export_circuitjs(import_circuitjs(xml).circuit)


def test_preview_op_that_fails_is_422_with_the_reason(client):
    op = {"op": "reconnect_pin", "component": "R9", "pin": "a", "node": "n1"}
    r = preview(client, _gallery("led_ok"), [op])
    assert r.status_code == 422 and r.json() == {"detail": "no component R9 in the circuit"}


def test_preview_unreadable_xml_is_400(client):
    r = preview(client, "<html/>", [])
    assert r.status_code == 400 and r.json() == {"detail": "not a CircuitJS circuit"}


def test_preview_too_large_is_413(client):
    r = client.post("/api/preview", content=b"x" * (MAX_BYTES + 1), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


@pytest.mark.parametrize("body", [b"not json", b"[]", b"{}", json.dumps({"circuitjs": 5, "ops": []}).encode(),
                                  json.dumps({"circuitjs": "<cir/>"}).encode(),
                                  json.dumps({"circuitjs": "<cir/>", "ops": [{"op": "explode"}]}).encode(),
                                  json.dumps({"circuitjs": "<cir/>", "ops": {}}).encode()])
def test_preview_bad_body_is_422(client, body):
    r = client.post("/api/preview", content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_preview_caps_the_number_of_ops(client):
    op = {"op": "set_param", "component": "R1", "param": "r", "value": 100}
    assert preview(client, _gallery("led_ok"), [op] * 7).status_code == 422
    assert preview(client, _gallery("led_ok"), [op] * 6).status_code == 200


def test_preview_shares_the_check_rate_limit(client):
    xml = _gallery("led_ok")
    codes = [preview(client, xml, []).status_code for _ in range(9)]
    assert codes[:8] == [200] * 8 and codes[8] == 429


def test_preview_never_calls_the_sim_or_a_model(client, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("preview must not simulate")
    monkeypatch.setattr(app_module, "SIM", boom)
    assert preview(client, _gallery("led_ok"), []).status_code == 200
