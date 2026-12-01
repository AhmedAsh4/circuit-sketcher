import copy
from pathlib import Path

import pytest

LED = {"schema_version": 1, "components": [
    {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 9}},
    {"id": "R1", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": "470"}},
    {"id": "D1", "kind": "led", "pins": {"a": "n1", "k": "0"}, "params": {"vf": 2.0, "if_max": 0.02}},
]}

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def led_circuit():
    from circuit_sketcher.circuit.schema import Circuit
    return Circuit.model_validate(copy.deepcopy(LED))


@pytest.fixture
def make():
    from circuit_sketcher.circuit.schema import Circuit

    def _make(rows):
        return Circuit.model_validate({
            "schema_version": 1,
            "components": [{"id": i, "kind": k, "pins": p, "params": q} for i, k, p, q in rows],
        })
    return _make


@pytest.fixture
def fixture_text():
    def _read(name: str) -> str:
        return (FIXTURES / name).read_text(encoding="utf-8")
    return _read
