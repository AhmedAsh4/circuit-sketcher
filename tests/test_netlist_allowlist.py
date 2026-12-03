from pathlib import Path

import pytest

from circuit_sketcher.circuit.netlist import Ac, Op, build_netlist
from circuit_sketcher.sim.validate import validate_netlist


def test_builder_output_passes(led_circuit):
    validate_netlist(build_netlist(led_circuit, [Op(), Ac()]))


def test_opamp_builder_output_passes(make):
    c = make([("U1", "opamp", {"inp": "a", "inn": "b", "out": "b", "vcc": "vcc", "vee": "vee"}, {})])
    validate_netlist(build_netlist(c, [Op()]))


@pytest.mark.parametrize("line", [".control", ".endc", ".include /etc/passwd", ".lib x", ".exec", ".options x",
                                  "shell rm -rf /", "R1 a b `x`", "R1 a b $(x)", ".CONTROL",
                                  "*# shell id", "*ng_script", "  *NG_SCRIPT", "*ngspice command"])
def test_rejects(line):
    with pytest.raises(ValueError, match="line 2"):
        validate_netlist(f"* t\n{line}\n.end")


@pytest.mark.parametrize("text", [
    "* t\nR1 a b 1\r.control\n.end",   # carriage return could hide a second line
    "* t\nR1 a b 1\x0b.control\n.end",
    "* t\nR1 a b 1 .control\n.end",
    "* t\nR1 a b 1\x00\n.end",
])
def test_rejects_odd_line_breaks_and_control_characters(text):
    with pytest.raises(ValueError, match="line 2"):
        validate_netlist(text)


def test_worker_copy_identical():
    root = Path(__file__).parents[1]
    assert (root / "src/circuit_sketcher/sim/validate.py").read_bytes() == (root / "sim-worker/validate.py").read_bytes()


def test_first_line_ng_script_is_rejected():
    # ngspice runs a deck whose first line starts with *ng_script as a command script
    with pytest.raises(ValueError, match="line 1"):
        validate_netlist("*ng_script\nshell id\n.end")


def test_ordinary_comments_still_pass():
    validate_netlist("* circuit-sketcher\n* a normal comment, even one with # inside\nR1 a b 1\n.end")
