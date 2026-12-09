"""Starts the built web app and the API on free ports for the e2e tests; stops them afterwards."""
import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"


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


def track_page_errors(page, *, allow_404_urls: tuple[str, ...] = ()) -> tuple[list[str], list[str]]:
    """Collect unexpected page/console errors, ignoring the known CircuitJS service-worker 404."""
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    def on_console(msg) -> None:
        if msg.type != "error":
            return
        text = msg.text
        loc = (msg.location or {}).get("url", "")
        if (
            "service-worker.js" in text
            or "serviceworker" in text.lower()
            or "service-worker.js" in loc
            or text == "A bad HTTP response code (404) was received when fetching the script."
        ):
            return
        if allow_404_urls and any(loc.endswith(suffix) for suffix in allow_404_urls):
            return
        console_errors.append(f"{text} ({loc})" if loc else text)

    page.on("console", on_console)
    return page_errors, console_errors


def export_circuit(page) -> str:
    """Return `CircuitJS1.exportCircuit()` from the embedded iframe."""
    frame = next(f for f in page.frames if f != page.main_frame)
    return frame.evaluate("() => CircuitJS1.exportCircuit()")


@contextmanager
def serve_app(logs: Path, env: dict[str, str], *, sim_unavailable: bool = False, scripted: bool = False):
    """Builds the web app, then yields the URL of `vite preview` proxying to a fresh API.

    `env` is added to the API's environment with `{web}` substituted for the web base URL.
    With `sim_unavailable` the sim worker URL points at the API itself (instant 404).
    With `scripted` the API runs `tests.e2e.scripted_api` (deterministic fake models, in-memory store).
    """
    build = subprocess.run([shutil.which("npm"), "--prefix", str(WEB), "run", "build"], capture_output=True, text=True)
    assert build.returncode == 0, build.stdout[-2000:] + build.stderr[-2000:]
    api_port, web_port = _free_port(), _free_port()
    base = f"http://127.0.0.1:{web_port}"
    formatted_env = {k: v.replace("{web}", base) for k, v in env.items()}
    api_env = {**os.environ, **formatted_env}
    if scripted and "DATABASE_URL" not in formatted_env:
        api_env["DATABASE_URL"] = ""
    if sim_unavailable:
        api_env["SIM_WORKER_URL"] = f"http://127.0.0.1:{api_port}"
    api_cmd = (
        [sys.executable, "-m", "tests.e2e.scripted_api", "--port", str(api_port)]
        if scripted
        else [sys.executable, "-m", "uvicorn", "circuit_sketcher.api.app:app", "--port", str(api_port)]
    )
    with open(logs / "api.log", "w") as api_log, open(logs / "web.log", "w") as web_log:
        api = subprocess.Popen(api_cmd, cwd=ROOT, env=api_env, stdout=api_log, stderr=subprocess.STDOUT)
        web = subprocess.Popen(
            ["node", str(WEB / "node_modules" / "vite" / "bin" / "vite.js"), "preview", "--port", str(web_port), "--strictPort"],
            cwd=WEB, env={**os.environ, "API_TARGET": f"http://127.0.0.1:{api_port}"},
            stdout=web_log, stderr=subprocess.STDOUT)
        try:
            try:
                _wait_up(f"http://127.0.0.1:{api_port}/api/health")
                _wait_up(base + "/")
            except RuntimeError as err:
                raise RuntimeError(f"{err}\napi: {(logs / 'api.log').read_text()}\nweb: {(logs / 'web.log').read_text()}") from None
            yield base
        finally:
            for proc in (web, api):
                proc.terminate()
                proc.wait(timeout=10)
