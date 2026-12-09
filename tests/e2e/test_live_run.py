"""A real agent run in the built web app: mock GitHub sign-in, Fix it, read the proposal, Approve, then the outcome.

Needs LIVE_RUNS=1 (set here), the model keys, QUICKFIX_MODEL and FALLBACK_MODEL in .env or the environment, and the sim
worker on its default URL, because the outcome comes from a simulation. It builds the web app and
starts the API itself, so it skips when BASE_URL points at a deployment.
"""
import os

import pytest

from evals.env import missing_live_vars
from tests.e2e.appserver import serve_app
from tests.e2e.mock_oauth import mock_github

pytestmark = [pytest.mark.e2e, pytest.mark.network]

LED_MESSAGE = "no current-limiting resistor"  # rules.py LED_NO_RESISTOR message
OUTCOME = "Fixed and checked by simulation."  # graph.FIXED
PROPOSAL_MS = 60000
OUTCOME_MS = 60000


def require_live_env() -> None:
    """Skip, naming what is missing, unless this machine can run the agent for real. Reads .env first."""
    if os.environ.get("BASE_URL"):
        pytest.skip("a deployment has no live runs; this test starts its own server")
    missing = missing_live_vars()
    if missing:
        pytest.skip(f"live run not tried: {', '.join(missing)} not set in .env or the environment")


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    require_live_env()
    with mock_github() as gh_origin:
        env = {
            "LIVE_RUNS": "1",
            "PUBLIC_ORIGIN": "{web}",
            "GITHUB_CLIENT_ID": "e2e-client-id",
            "GITHUB_CLIENT_SECRET": "e2e-client-secret",
            "GITHUB_OAUTH_ORIGIN": gh_origin,
            "GITHUB_API_ORIGIN": gh_origin,
        }
        with serve_app(tmp_path_factory.mktemp("servers"), env) as base:
            yield base


def test_live_run_fixes_the_led(page, app_url):
    page.goto(app_url + "/")
    page.locator("ul[aria-live] li", has_text=LED_MESSAGE).wait_for(timeout=10000)

    page.get_by_role("button", name="Sign in with GitHub").first.click()
    page.get_by_text("Signed in as e2e-alice.").wait_for(timeout=15000)
    page.locator("ul[aria-live] li", has_text=LED_MESSAGE).wait_for(timeout=10000)

    page.get_by_role("button", name="Fix it").click()

    card = page.get_by_role("region", name="Proposed fix")
    card.wait_for(timeout=PROPOSAL_MS)
    card.get_by_role("button", name="Approve", exact=True).click()

    page.get_by_text(OUTCOME).wait_for(timeout=OUTCOME_MS)
