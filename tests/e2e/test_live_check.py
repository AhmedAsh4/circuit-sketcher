"""Live check in the built web app: issue list and marked snapshot.

With BASE_URL set, runs against that deployment and starts nothing. Otherwise it builds the
web app and starts uvicorn and `vite preview` on free ports, with the sim worker URL pointed
at a server that is not a worker, so the sim is always unavailable.
"""
import os
from urllib.parse import unquote

import pytest

from tests.e2e.appserver import serve_app

pytestmark = pytest.mark.e2e

LED_MESSAGE = "no current-limiting resistor"  # rules.py LED_NO_RESISTOR message
SIM_OFF = "Simulation unavailable, showing drawing checks only."
NO_PROBLEMS = "No problems found."
DEADLINE_MS = 1000


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    if os.environ.get("BASE_URL"):
        yield os.environ["BASE_URL"].rstrip("/"), False
        return
    with serve_app(tmp_path_factory.mktemp("servers"), {"LIVE_RUNS": "1"}, sim_unavailable=True, scripted=True) as base:
        yield base, True


# Timings are taken in the page (Date.now) so Playwright's polling delay is not counted.
# The iframe records when CircuitJS sets window.CircuitJS1 (what waitForSim waits for); the
# app page records when each issue-list text first appears.
_TIMING_SCRIPT = """(() => {
  if (window === window.top) {
    window.__items = [];
    new MutationObserver(() => {
      for (const li of document.querySelectorAll('ul[aria-live] li'))
        if (!window.__items.some(e => e.text === li.textContent)) window.__items.push({ text: li.textContent, at: Date.now() });
    }).observe(document, { subtree: true, childList: true, characterData: true });
  } else {
    let sim;
    Object.defineProperty(window, 'CircuitJS1', { configurable: true, get: () => sim, set: (v) => {
      sim = v;
      try { if (!window.top.__simReady) window.top.__simReady = Date.now(); } catch (e) {}
    } });
  }
})()"""


def _first_seen_after(page, text: str, after_ms: int) -> int:
    return page.evaluate(
        "([text, after]) => (window.__items.find(e => e.text.includes(text) && e.at >= after) || {}).at",
        [text, after_ms])


def test_live_check(page, app_url):
    base, sim_stopped = app_url
    page.add_init_script(_TIMING_SCRIPT)
    page.goto(base + "/")

    item = page.locator("ul[aria-live] li", has_text=LED_MESSAGE)
    item.wait_for(timeout=30000)  # page load over the network; the check's own latency is asserted below
    sim_ready = page.evaluate("() => window.__simReady")
    assert sim_ready and _first_seen_after(page, LED_MESSAGE, 0) - sim_ready < DEADLINE_MS

    snapshot = page.locator('img[alt="Circuit with problem markers"]')
    snapshot.wait_for(timeout=5000)
    svg = unquote(snapshot.get_attribute("src").split(",", 1)[1])
    assert svg.count("<circle") == 1

    if sim_stopped:
        page.get_by_text(SIM_OFF).wait_for(timeout=1000)
        assert item.is_visible()

    selected = page.evaluate("() => Date.now()")
    page.select_option("select", label="LED with resistor")
    page.locator("ul[aria-live] li", has_text=NO_PROBLEMS).wait_for(timeout=5000)
    assert _first_seen_after(page, NO_PROBLEMS, selected) - selected < DEADLINE_MS
