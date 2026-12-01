import os
import time

import httpx
import pytest

from circuit_sketcher.circuit.netlist import Op, build_netlist
from circuit_sketcher.sim.client import SimError, run_netlist

pytestmark = pytest.mark.integration

BASE_URL = os.environ.get("SIM_WORKER_URL", "http://127.0.0.1:8001")


def test_led_op_runs(led_circuit):
    raw = run_netlist(build_netlist(led_circuit, [Op()]))
    assert "Plotname:" in raw
    assert raw.isascii() and "�" not in raw  # ASCII raw file, not binary
    assert "Values:\n0\t" in raw


def test_nonconverging_returns_error_fast():
    netlist = "* t\nV1 a 0 DC 1\nV2 a 0 DC 2\nR1 a 0 1k\n.op\n.end\n"
    start = time.monotonic()
    with pytest.raises(SimError):
        run_netlist(netlist)
    assert time.monotonic() - start < 12


def test_slow_simulation_is_cut_off_with_an_error():
    # A 2000-section RC ladder at a 1 ps step is slow per step and saves one vector.
    rows = ["* t", "V1 n1 0 SIN(0 1 1e6)"]
    for i in range(1, 2000):
        rows += [f"R{i} n{i} n{i + 1} 1", f"C{i} n{i + 1} 0 1n"]
    netlist = "\n".join(rows + [".save v(n1)", ".tran 1p 1", ".end"]) + "\n"
    start = time.monotonic()
    with pytest.raises(SimError, match="timeout"):
        run_netlist(netlist)
    assert time.monotonic() - start < 12


def test_worker_rejects_control():
    r = httpx.post(f"{BASE_URL}/simulate", json={"netlist": "* t\n.control\nshell ls\n.endc\n.end"}, timeout=12)
    body = r.json()
    assert body["ok"] is False
    assert "line 2" in body["error"]
