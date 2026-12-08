"""A recorded replay in the built web app: the badge, the read-only approval card, the canvas, the proof and the issue list.

With BASE_URL set, runs against that deployment (which has its sim worker) and starts nothing.
Otherwise it builds the web app and starts the API without LIVE_RUNS: replays never need it. The
proof is a simulation. When the sim worker answers (`docker compose -f docker-compose.yml -f
docker-compose.dev.yml up -d --build sim-worker`) the test asserts the proof strip; when it does
not, the API is pointed at a server that is not a worker and the test asserts the page says
"Not verified: the simulator is unavailable." instead. Recording a replay needs the owner's model
keys, so until `replays/led_no_resistor.json` exists the module skips.
"""
import json
import os
from pathlib import Path

import httpx
import pytest

from circuit_sketcher.sim.client import DEFAULT_WORKER_URL
from tests.e2e.appserver import serve_app

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
REPLAY_FILE = ROOT / "replays" / "led_no_resistor.json"
LED_MESSAGE = "no current-limiting resistor"  # rules.py LED_NO_RESISTOR message
NO_PROBLEMS = "No problems found."
NOT_VERIFIED = "Not verified: the simulator is unavailable."
PROOF_TITLE = "Checked by ngspice"
LED_LIMIT = "limit 20.0 mA"
DEADLINE_MS = 15000

if not os.environ.get("BASE_URL") and not REPLAY_FILE.exists():
    pytest.skip("replays/led_no_resistor.json is not recorded yet (it needs the owner's model keys; "
                "see scripts/record_replay.py)", allow_module_level=True)


def _badge() -> str:
    """The replay line the page shows: the label, the model without its provider, the recording date."""
    replay = json.loads(REPLAY_FILE.read_text(encoding="utf-8"))
    return f"Replay of a real run, {replay['model'].rsplit(':', 1)[-1]}, {replay['recorded_at'][:10]}"


def _sim_worker_up() -> bool:
    url = os.environ.get("SIM_WORKER_URL", DEFAULT_WORKER_URL).rstrip("/") + "/health"
    try:
        httpx.get(url, timeout=2.0).raise_for_status()
    except httpx.HTTPError:
        return False
    return True


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    """(base URL, whether a simulation runs behind it)."""
    if os.environ.get("BASE_URL"):
        yield os.environ["BASE_URL"].rstrip("/"), True
        return
    sim_up = _sim_worker_up()
    env = {"LIVE_RUNS": ""}  # a replay must not depend on the live flag
    with serve_app(tmp_path_factory.mktemp("servers"), env, sim_unavailable=not sim_up) as base:
        yield base, sim_up


def _export(page) -> str:
    frame = next(f for f in page.frames if f != page.main_frame)
    return frame.evaluate("() => CircuitJS1.exportCircuit()")


def test_replay_fixes_the_led(page, app_url):
    app_url, sim_up = app_url
    page.goto(app_url + "/")
    page.locator("ul[aria-live] li", has_text=LED_MESSAGE).wait_for(timeout=30000)
    before = _export(page)

    page.get_by_role("button", name="Fix it").click()

    page.get_by_text(_badge()).wait_for(timeout=DEADLINE_MS)
    card = page.get_by_role("region", name="Proposed fix")
    card.wait_for(timeout=DEADLINE_MS)
    assert card.get_by_role("button").count() == 0, "the replayed card must be read-only"
    card.get_by_text("Decision: approved").wait_for(timeout=DEADLINE_MS)

    # The preview itself is covered by web/src/preview.test.ts: a replay's gap is too short to time here.
    if sim_up:
        page.get_by_role("heading", name=PROOF_TITLE).wait_for(timeout=DEADLINE_MS)
        page.get_by_text(LED_LIMIT).first.wait_for(timeout=DEADLINE_MS)
    else:
        page.get_by_text(NOT_VERIFIED).wait_for(timeout=DEADLINE_MS)
        assert page.get_by_role("heading", name=PROOF_TITLE).count() == 0
    page.locator("ul[aria-live] li", has_text=NO_PROBLEMS).wait_for(timeout=DEADLINE_MS)
    assert _export(page) != before


def test_replay_shows_the_overcurrent_strip(page, app_url):
    app_url, sim_up = app_url
    if not sim_up:
        pytest.skip("requires the sim worker (see module docstring)")
    page.goto(app_url + "/")
    page.locator("ul[aria-live] li").first.wait_for(timeout=30000)
    page.select_option("select", label="LED with a resistor too small")
    page.locator("ul[aria-live] li", has_text="maximum is 0.02 A").wait_for(timeout=10000)
    page.get_by_role("button", name="Fix it").click()

    page.get_by_role("heading", name=PROOF_TITLE).wait_for(timeout=DEADLINE_MS)
    page.get_by_text(LED_LIMIT).first.wait_for(timeout=DEADLINE_MS)
    page.locator(".proof-figures .is-before").wait_for(timeout=DEADLINE_MS)
    page.locator("ul[aria-live] li", has_text=NO_PROBLEMS).wait_for(timeout=DEADLINE_MS)


def test_replay_works_on_live_drifting_bjt(page, app_url):
    app_url, sim_up = app_url
    page.goto(app_url + "/")
    page.locator("ul[aria-live] li").first.wait_for(timeout=30000)
    page.select_option("select", label="Transistor switch with its base cut")
    page.locator("ul[aria-live] li", has_text="Pin b of Q1").wait_for(timeout=10000)
    page.wait_for_timeout(600)  # let CircuitJS update live vBE/vBC before Fix it checks edit state
    page.get_by_role("button", name="Fix it").click()

    card = page.get_by_role("region", name="Proposed fix")
    card.wait_for(timeout=DEADLINE_MS)
    card.get_by_text("Decision: approved").wait_for(timeout=DEADLINE_MS)
    if sim_up:
        page.get_by_role("heading", name=PROOF_TITLE).wait_for(timeout=DEADLINE_MS)
    else:
        page.get_by_text(NOT_VERIFIED).wait_for(timeout=DEADLINE_MS)
    page.locator("ul[aria-live] li", has_text=NO_PROBLEMS).wait_for(timeout=DEADLINE_MS)
