"""Public legal/info pages, custom 404, SEO assets, discard-edits dialog, and cookie notice."""
import os

import pytest

from tests.e2e.appserver import export_circuit, serve_app, track_page_errors

pytestmark = pytest.mark.e2e

PUBLIC_ROUTES = ("/about", "/contact", "/privacy", "/terms", "/cookies")
SEO_ASSETS = ("/robots.txt", "/sitemap.xml", "/favicon.svg", "/og-image.png")
LED_MESSAGE = "no current-limiting resistor"
NO_PROBLEMS = "No problems found."
DEADLINE_MS = 15000


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    if os.environ.get("BASE_URL"):
        yield os.environ["BASE_URL"].rstrip("/")
        return
    with serve_app(tmp_path_factory.mktemp("public-servers"), {"LIVE_RUNS": "1"}, sim_unavailable=True, scripted=True) as base:
        yield base


def test_public_pages_404_and_seo_assets(page, app_url):
    page_errors, console_errors = track_page_errors(page, allow_404_urls=("/does-not-exist",))
    titles: set[str] = set()

    for route in PUBLIC_ROUTES:
        resp = page.goto(app_url + route)
        assert resp is not None and resp.status == 200, f"{route} returned {resp and resp.status}"
        title = page.title()
        assert title
        titles.add(title)

    assert len(titles) == len(PUBLIC_ROUTES)

    not_found = page.goto(app_url + "/does-not-exist")
    assert not_found is not None and not_found.status == 404
    page.get_by_role("heading", name="Page not found").wait_for(timeout=5000)

    for asset in SEO_ASSETS:
        resp = page.request.get(app_url + asset)
        assert resp.status == 200, f"{asset} returned {resp.status}"

    assert page_errors == []
    assert console_errors == []


def test_edited_switch_dialog_and_cookie_notice_persistence(page, app_url):
    page_errors, console_errors = track_page_errors(page)

    page.goto(app_url + "/")
    page.locator("ul[aria-live] li", has_text=LED_MESSAGE).wait_for(timeout=30000)

    notice = page.get_by_role("region", name="Cookie notice")
    notice.wait_for(timeout=5000)
    notice.get_by_role("button", name="Got it").click()
    notice.wait_for(state="hidden", timeout=5000)

    page.reload()
    page.locator("ul[aria-live] li", has_text=LED_MESSAGE).wait_for(timeout=30000)
    assert page.get_by_role("region", name="Cookie notice").count() == 0

    frame = next(f for f in page.frames if f != page.main_frame)
    before_xml = export_circuit(page)
    edited_xml = before_xml.replace('maxv="9"', 'maxv="10"', 1)
    assert edited_xml != before_xml
    with page.expect_response(lambda r: "/api/check" in r.url and r.status == 200, timeout=DEADLINE_MS):
        frame.evaluate("(text) => { CircuitJS1.importCircuit(text); }", edited_xml)

    page.select_option("select", label="LED with resistor")
    dialog = page.get_by_role("dialog")
    dialog.wait_for(timeout=5000)
    dialog.get_by_text("Discard your edits?").wait_for(timeout=5000)
    page.keyboard.press("Escape")
    dialog.wait_for(state="hidden", timeout=5000)
    assert 'maxv="10"' in export_circuit(page)

    page.select_option("select", label="LED with resistor")
    dialog.wait_for(timeout=5000)
    dialog.get_by_role("button", name="Discard and switch").click()
    page.locator("ul[aria-live] li", has_text=NO_PROBLEMS).wait_for(timeout=DEADLINE_MS)

    assert page_errors == []
    assert console_errors == []
