"""Serve web/public on 127.0.0.1 and open the built CircuitJS in a Playwright page.

Shared by the e2e tests and the capture and probe scripts. Needs the build from
scripts/build_circuitjs.py.
"""
import contextlib
import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "web" / "public"
HOST_PAGE = "/__cjs_host.html"


def entry_name() -> str:
    """The CircuitJS entry HTML file name, VERSION line 3."""
    return (ROOT / "third_party" / "circuitjs" / "VERSION").read_text(encoding="utf-8").split()[2]


class _Handler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != HOST_PAGE:
            return super().do_GET()
        body = (f'<!doctype html><iframe id="cjs" src="/circuitjs/{entry_name()}" '
                'width="1000" height="700"></iframe>').encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


@contextlib.contextmanager
def serve_public() -> Iterator[str]:
    """Yield the base URL of a static server for web/public on a free port."""
    if not (PUBLIC / "circuitjs" / entry_name()).is_file():
        raise FileNotFoundError("no CircuitJS build: run `uv run python scripts/build_circuitjs.py`")
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Handler, directory=str(PUBLIC)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def open_sim(page, base_url: str, timeout_ms: int = 15000):
    """Load the host page and return the CircuitJS frame once `CircuitJS1` exists."""
    page.goto(base_url + HOST_PAGE)
    frame = page.locator("#cjs").element_handle().content_frame()
    frame.wait_for_function("() => !!window.CircuitJS1", timeout=timeout_ms)
    return frame


def import_and_export(frame, text: str) -> str:
    """Import a circuit, pause the sim so no live state leaks in, and return the XML export."""
    return frame.evaluate(
        """async (text) => {
            await window.CircuitJS1.importCircuit(text, false);
            window.CircuitJS1.setSimRunning(false);
            return window.CircuitJS1.exportCircuit();
        }""",
        text,
    )
