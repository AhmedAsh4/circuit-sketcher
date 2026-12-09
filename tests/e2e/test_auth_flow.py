"""Signed-in OAuth flow and live fix e2e test with a local mock GitHub provider and scripted model."""
import os

import httpx
import pytest

from circuit_sketcher.sim.client import DEFAULT_WORKER_URL
from tests.e2e.appserver import export_circuit, serve_app, track_page_errors
from tests.e2e.mock_oauth import mock_github

pytestmark = pytest.mark.e2e

LED_MESSAGE = "no current-limiting resistor"
NOT_VERIFIED = "Not verified: the simulator is unavailable."
PROOF_TITLE = "Checked by ngspice"
NO_PROBLEMS = "No problems found."
DEADLINE_MS = 15000


def _sim_worker_up() -> bool:
    url = os.environ.get("SIM_WORKER_URL", DEFAULT_WORKER_URL).rstrip("/") + "/health"
    try:
        httpx.get(url, timeout=2.0).raise_for_status()
    except httpx.HTTPError:
        return False
    return True


def _import_edit(page, xml: str) -> None:
    frame = next(f for f in page.frames if f != page.main_frame)
    with page.expect_response(lambda r: "/api/check" in r.url and r.status == 200, timeout=DEADLINE_MS):
        frame.evaluate("(text) => { CircuitJS1.importCircuit(text); }", xml)


@pytest.fixture(scope="module")
def auth_app(tmp_path_factory):
    sim_up = _sim_worker_up()
    with mock_github() as gh_origin:
        env = {
            "LIVE_RUNS": "1",
            "USER_DAILY_RUNS": "3",
            "PUBLIC_ORIGIN": "{web}",
            "GITHUB_CLIENT_ID": "e2e-client-id",
            "GITHUB_CLIENT_SECRET": "e2e-client-secret",
            "GITHUB_OAUTH_ORIGIN": gh_origin,
            "GITHUB_API_ORIGIN": gh_origin,
        }
        with serve_app(tmp_path_factory.mktemp("auth-servers"), env, sim_unavailable=not sim_up, scripted=True) as base:
            yield base, sim_up


def test_github_sign_in_preserves_edit_runs_live_fix_and_signs_out(page, auth_app):
    base, sim_up = auth_app
    page_errors, console_errors = track_page_errors(page)

    page.goto(base + "/")
    page.locator("ul[aria-live] li", has_text=LED_MESSAGE).wait_for(timeout=30000)

    before_xml = export_circuit(page)
    edited_xml = before_xml.replace('maxv="9"', 'maxv="10"', 1)
    assert edited_xml != before_xml
    _import_edit(page, edited_xml)

    page.get_by_role("button", name="Fix it").click()
    page.get_by_text("Live fixes send your circuit to Gemini or Groq.").wait_for(timeout=5000)
    assert page.get_by_role("region", name="Proposed fix").count() == 0

    page.get_by_role("button", name="Sign in with GitHub").first.click()
    page.get_by_text("Signed in as e2e-alice.").wait_for(timeout=DEADLINE_MS)
    page.get_by_text("Live · 3 of 3 left").wait_for(timeout=DEADLINE_MS)
    page.locator("ul[aria-live] li", has_text=LED_MESSAGE).wait_for(timeout=30000)
    assert 'maxv="10"' in export_circuit(page)

    page.get_by_role("button", name="Fix it").click()
    card = page.get_by_role("region", name="Proposed fix")
    card.wait_for(timeout=DEADLINE_MS)
    card.get_by_role("button", name="Approve", exact=True).click()

    if sim_up:
        page.get_by_role("heading", name=PROOF_TITLE).wait_for(timeout=DEADLINE_MS)
        page.locator("ul[aria-live] li", has_text=NO_PROBLEMS).wait_for(timeout=DEADLINE_MS)
    else:
        page.get_by_text(NOT_VERIFIED).wait_for(timeout=DEADLINE_MS)
    page.get_by_text("Live · 2 of 3 left").wait_for(timeout=DEADLINE_MS)

    page.get_by_role("button", name="Sign out").click()
    page.get_by_text("Signed out.").wait_for(timeout=5000)
    page.get_by_role("button", name="Sign in with GitHub").first.wait_for(timeout=5000)

    assert page_errors == []
    assert console_errors == []


def test_cancelled_oauth_shows_alert_and_clears_query(page, auth_app):
    base, _sim_up = auth_app
    page_errors, console_errors = track_page_errors(page)

    page.goto(base + "/?auth_error=cancelled")
    page.get_by_text("Sign-in was cancelled.").wait_for(timeout=10000)
    assert page.url.rstrip("/") == base.rstrip("/")

    assert page_errors == []
    assert console_errors == []
