"""A recorded replay in the built web app: the badge, the read-only approval card, the canvas and the issue list.

With BASE_URL set, runs against that deployment and starts nothing. Otherwise it builds the web
app and starts the API without LIVE_RUNS: replays never need it. Recording a replay needs the
owner's model keys, so until `replays/led_no_resistor.json` exists the test skips.
"""
import os
from pathlib import Path

import pytest

from tests.e2e.appserver import serve_app

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
REPLAY_FILE = ROOT / "replays" / "led_no_resistor.json"
LED_MESSAGE = "no current-limiting resistor"  # rules.py LED_NO_RESISTOR message
BADGE = "Replay of a real run"
NO_PROBLEMS = "No problems found."
DEADLINE_MS = 15000

if not os.environ.get("BASE_URL") and not REPLAY_FILE.exists():
    pytest.skip("replays/led_no_resistor.json is not recorded yet (it needs the owner's model keys; "
                "see scripts/record_replay.py)", allow_module_level=True)


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    if os.environ.get("BASE_URL"):
        yield os.environ["BASE_URL"].rstrip("/")
        return
    env = {"LIVE_RUNS": ""}  # a replay must not depend on the live flag
    with serve_app(tmp_path_factory.mktemp("servers"), env, sim_unavailable=True) as base:
        yield base


def _export(page) -> str:
    frame = next(f for f in page.frames if f != page.main_frame)
    return frame.evaluate("() => CircuitJS1.exportCircuit()")


def test_replay_fixes_the_led(page, app_url):
    page.goto(app_url + "/")
    page.locator("ul[aria-live] li", has_text=LED_MESSAGE).wait_for(timeout=10000)
    before = _export(page)

    page.get_by_role("button", name="Fix it").click()

    page.get_by_text(BADGE).wait_for(timeout=DEADLINE_MS)
    card = page.get_by_role("region", name="Proposed fix")
    card.wait_for(timeout=DEADLINE_MS)
    assert card.get_by_role("button").count() == 0, "the replayed card must be read-only"
    card.get_by_text("Decision: approved").wait_for(timeout=DEADLINE_MS)

    page.locator("ul[aria-live] li", has_text=NO_PROBLEMS).wait_for(timeout=DEADLINE_MS)
    assert _export(page) != before
