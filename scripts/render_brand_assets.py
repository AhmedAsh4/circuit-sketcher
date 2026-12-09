"""Render OG image, Apple touch icon, and favicon.ico from HTML/SVG via Playwright."""
from __future__ import annotations

import functools
import http.server
import socketserver
import struct
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "web" / "public"
OG_TEMPLATE = "/scripts/brand/og.html"
FAVICON_SVG = "/web/public/favicon.svg"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


def _build_ico(png_frames: list[tuple[int, bytes]]) -> bytes:
    """Pack one or more square PNG blobs into a valid PNG-in-ICO container."""
    count = len(png_frames)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + count * 16
    directory = bytearray()
    payloads = bytearray()
    for size, blob in png_frames:
        dim = 0 if size >= 256 else size
        directory.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        payloads.extend(blob)
        offset += len(blob)
    return header + bytes(directory) + bytes(payloads)


def render_all() -> None:
    handler = functools.partial(_QuietHandler, directory=str(ROOT))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
            page.goto(f"{base}{OG_TEMPLATE}", wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(PUBLIC_DIR / "og-image.png"))

            icon_svg = (PUBLIC_DIR / "favicon.svg").read_text(encoding="utf-8")
            icon_html = (
                "<!doctype html><html><body style='margin:0;width:100vw;height:100vh;overflow:hidden'>"
                + icon_svg.replace('width="64" height="64"', 'width="100%" height="100%"')
                + "</body></html>"
            )

            page.set_viewport_size({"width": 180, "height": 180})
            page.set_content(icon_html)
            page.screenshot(path=str(PUBLIC_DIR / "apple-touch-icon.png"))

            frames: list[tuple[int, bytes]] = []
            for size in (16, 32):
                page.set_viewport_size({"width": size, "height": size})
                page.set_content(icon_html)
                frames.append((size, page.screenshot()))

            (PUBLIC_DIR / "favicon.ico").write_bytes(_build_ico(frames))
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    render_all()
