"""HTTP client for the sim worker."""
import os
from typing import Sequence

import httpx

from ..circuit.netlist import Analysis, build_netlist
from ..circuit.schema import Circuit
from .parse import SimResult, parse_raw_ascii, sim_result

# 127.0.0.1, not localhost: on Windows "localhost" tries IPv6 first and adds about 2 s per request.
DEFAULT_WORKER_URL = "http://127.0.0.1:8001"


class SimError(Exception):
    """The simulation did not produce a result. `log` holds ngspice output when there is any."""

    def __init__(self, message: str, log: str = ""):
        super().__init__(message)
        self.message = message
        self.log = log


def run_netlist(netlist: str, timeout_s: float = 12.0) -> str:
    """Send a netlist to the worker and return the raw ASCII output, or raise SimError."""
    url = os.environ.get("SIM_WORKER_URL", DEFAULT_WORKER_URL).rstrip("/") + "/simulate"
    try:
        response = httpx.post(url, json={"netlist": netlist}, timeout=timeout_s)
        response.raise_for_status()
        body = response.json()
    except httpx.TimeoutException:
        raise SimError(f"the sim worker did not answer within {timeout_s:g} s") from None
    except (httpx.HTTPError, ValueError) as err:
        raise SimError(f"the sim worker is unavailable or sent a bad reply: {err}") from err
    if not body.get("ok") or body.get("raw") is None:
        raise SimError(body.get("error") or "the simulation failed", body.get("log") or "")
    return body["raw"]


def simulate(c: Circuit, analyses: Sequence[Analysis]) -> SimResult:
    """Build the netlist, run it on the worker and parse the result. Raises SimError on any failure."""
    raw = run_netlist(build_netlist(c, analyses))
    try:
        return sim_result(parse_raw_ascii(raw))
    except ValueError as err:
        raise SimError(str(err)) from err
