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


@contextmanager
def serve_app(logs: Path, env: dict[str, str], *, sim_unavailable: bool = False):
    """Builds the web app, then yields the URL of `vite preview` proxying to a fresh uvicorn.

    `env` is added to the API's environment. With `sim_unavailable` the sim worker URL points at
    the API itself, which has no /simulate: an instant 404, so the sim is always unavailable. A
    closed port would take about 2 s to refuse on Windows.
    """
    build = subprocess.run([shutil.which("npm"), "--prefix", str(WEB), "run", "build"], capture_output=True, text=True)
    assert build.returncode == 0, build.stdout[-2000:] + build.stderr[-2000:]
    api_port, web_port = _free_port(), _free_port()
    api_env = {**os.environ, **env}
    if sim_unavailable:
        api_env["SIM_WORKER_URL"] = f"http://127.0.0.1:{api_port}"
    with open(logs / "api.log", "w") as api_log, open(logs / "web.log", "w") as web_log:
        api = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "circuit_sketcher.api.app:app", "--port", str(api_port)],
            cwd=ROOT, env=api_env, stdout=api_log, stderr=subprocess.STDOUT)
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
            yield base
        finally:
            for proc in (web, api):
                proc.terminate()
                proc.wait(timeout=10)
