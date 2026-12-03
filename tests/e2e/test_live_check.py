"""Live check in the built web app: issue list and marked snapshot.

With BASE_URL set, runs against that deployment and starts nothing. Otherwise it builds the
web app and starts uvicorn and `vite preview` on free ports, with the sim worker URL pointed
at a server that is not a worker, so the sim is always unavailable.
"""
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
LED_MESSAGE = "no current-limiting resistor"  # rules.py LED_NO_RESISTOR message
SIM_OFF = "Simulation unavailable, showing drawing checks only."
NO_PROBLEMS = "No problems found."
DEADLINE_MS = 1000


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_up(url: str, timeout_s: float = 30.0) -> None:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            httpx.get(url, timeout=1.0)
            return
        except httpx.HTTPError:
            time.sleep(0.2)
    raise RuntimeError(f"{url} did not come up")


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    if os.environ.get("BASE_URL"):
        yield os.environ["BASE_URL"].rstrip("/"), False
        return
    build = subprocess.run([shutil.which("npm"), "--prefix", str(WEB), "run", "build"], capture_output=True, text=True)
    assert build.returncode == 0, build.stdout[-2000:] + build.stderr[-2000:]
    api_port, web_port = _free_port(), _free_port()
    logs = tmp_path_factory.mktemp("servers")
    with open(logs / "api.log", "w") as api_log, open(logs / "web.log", "w") as web_log:
        api = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "circuit_sketcher.api.app:app", "--port", str(api_port)],
            # The "worker" is the API itself, which has no /simulate: an instant 404, so the sim is
            # unavailable. A closed port would take about 2 s to refuse on Windows.
            cwd=ROOT, env={**os.environ, "SIM_WORKER_URL": f"http://127.0.0.1:{api_port}"},
            stdout=api_log, stderr=subprocess.STDOUT)
        web = subprocess.Popen(
            ["node", str(WEB / "node_modules" / "vite" / "bin" / "vite.js"), "preview", "--port", str(web_port), "--strictPort"],
            cwd=WEB, env={**os.environ, "API_TARGET": f"http://127.0.0.1:{api_port}"},
            stdout=web_log, stderr=subprocess.STDOUT)
        try:
            base = f"http://127.0.0.1:{web_port}"
            try:
                _wait_up(f"http://127.0.0.1:{api_port}/api/health")
                _wait_up(base + "/")
            except RuntimeError as err:
                raise RuntimeError(f"{err}\napi: {(logs / 'api.log').read_text()}\nweb: {(logs / 'web.log').read_text()}") from None
            yield base, True
        finally:
            for proc in (web, api):
                proc.terminate()
                proc.wait(timeout=10)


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
    item.wait_for(timeout=10000)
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
