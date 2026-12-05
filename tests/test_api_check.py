import json
import time

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from circuit_sketcher.api import app as app_module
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
    assert set(body) == {"circuit", "issues", "sim"}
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
