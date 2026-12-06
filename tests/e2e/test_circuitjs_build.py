from urllib.parse import urlparse

import pytest

from scripts.cjs_browser import import_and_export, open_sim, serve_public

pytestmark = pytest.mark.e2e

# Spike A's LED across a 9 V source, in classic line text (162 is the LED dump type).
LED_CLASSIC = """$ 1 0.000005 10.20027730826997 50 5 50 5e-11
v 96 224 96 96 0 0 40 9 0 0 0.5
r 96 96 224 96 0 470
162 224 96 224 224 2 default-led 1 0 0 0.01
w 96 224 224 224 0
g 96 224 96 256 0 0
"""


def test_build_loads_and_round_trips_an_led(page):
    console, hosts = [], set()
    page.on("console", lambda m: console.append(m.text))
    page.on("request", lambda r: hosts.add(urlparse(r.url).hostname) if r.url.startswith("http") else None)
    with serve_public() as base:
        frame = open_sim(page, base)
        assert frame.evaluate("() => typeof window.CircuitJS1") == "object"
        assert "<LED" in import_and_export(frame, LED_CLASSIC)
    assert not [t for t in console if "can't load element classes" in t]
    assert hosts == {"127.0.0.1"}
