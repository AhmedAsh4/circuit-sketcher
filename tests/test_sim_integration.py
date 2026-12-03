import os
import time

import httpx
import pytest

from circuit_sketcher.circuit.netlist import Op, build_netlist
from circuit_sketcher.circuit.schema import AcCutoff, DutyCycle, Frequency, Spec
from circuit_sketcher.circuit.specs import analyses_for, evaluate_spec
from circuit_sketcher.sim.client import SimError, run_netlist, simulate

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


def test_rc_end_to_end(rc_circuit):
    spec = Spec(targets=(AcCutoff(in_node="in", out_node="out", target_hz=1000, tol=0.05),))
    result = simulate(rc_circuit, analyses_for(rc_circuit, spec))
    [res] = evaluate_spec(rc_circuit, spec, result)
    assert res.passed, res.detail


@pytest.mark.parametrize("vee", [12.0, 13.16])
def test_op_amp_follower_converges(make, vee):
    # 100% feedback made the old hard-clipped 1e5 gain model jump between rails in .op.
    c = make([("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 12.0}),
              ("V2", "vsource", {"p": "0", "n": "vee"}, {"dc": vee}),
              ("V3", "vsource", {"p": "in", "n": "0"}, {"dc": 0.1}),
              ("U1", "opamp", {"inp": "in", "inn": "fb", "out": "out", "vcc": "vcc", "vee": "vee"}, {}),
              ("R1", "resistor", {"a": "out", "b": "fb"}, {"r": 10000.0})])
    op = simulate(c, [Op()]).op
    assert abs(op.get("v(out)", op.get("out")) - 0.1) < 1e-3


def test_op_amp_astable_end_to_end(astable_circuit):
    spec = Spec(targets=(Frequency(node="out", target_hz=4550, tol=0.1), DutyCycle(node="out", target=0.5, tol=0.05)))
    results = evaluate_spec(astable_circuit, spec, simulate(astable_circuit, analyses_for(astable_circuit, spec)))
    assert all(r.passed for r in results), [r.detail for r in results]


def test_worker_rejects_control():
    r = httpx.post(f"{BASE_URL}/simulate", json={"netlist": "* t\n.control\nshell ls\n.endc\n.end"}, timeout=12)
    body = r.json()
    assert body["ok"] is False
    assert "line 2" in body["error"]


def test_worker_rejects_ng_script_first_line():
    # ngspice treats a deck whose first line starts *ng_script as a command script
    r = httpx.post(f"{BASE_URL}/simulate", json={"netlist": "*ng_script\nshell printf PWN%sED X\n.end"}, timeout=12)
    body = r.json()
    assert body["ok"] is False
    assert "line 1" in body["error"]


def test_check_led_ok_with_sim(fixture_text):
    from circuit_sketcher.check import run_check
    r = run_check(fixture_text("circuitjs/led_ok.xml"))
    assert r.sim_ok is True and r.sim_error is None and r.issues == []
