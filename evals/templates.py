"""Clean template circuits that the fault generator breaks on purpose."""
from circuit_sketcher.circuit.schema import Circuit


def _circuit(*components: dict) -> Circuit:
    return Circuit.model_validate({"schema_version": 1, "components": list(components)})


def _part(id: str, kind: str, pins: dict, params: dict, **extra) -> dict:
    return {"id": id, "kind": kind, "pins": pins, "params": params, **extra}


TEMPLATES: dict[str, Circuit] = {
    "led_driver": _circuit(
        _part("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 9}),
        _part("R1", "resistor", {"a": "vcc", "b": "n1"}, {"r": 470}, rating={"power_w": 0.25}),
        _part("D1", "led", {"a": "n1", "k": "0"}, {"vf": 2.0, "if_max": 0.02}),
    ),
    "divider": _circuit(
        _part("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 12}),
        _part("R1", "resistor", {"a": "vcc", "b": "mid"}, {"r": 10_000}),
        _part("R2", "resistor", {"a": "mid", "b": "0"}, {"r": 4_700}),
    ),
    "rc_lowpass": _circuit(
        _part("V1", "vsource", {"p": "in", "n": "0"}, {"ac": 1}),
        _part("R1", "resistor", {"a": "in", "b": "out"}, {"r": 1_000}),
        _part("C1", "capacitor", {"a": "out", "b": "0"}, {"c": 159e-9}),
    ),
    "rc_highpass": _circuit(
        _part("V1", "vsource", {"p": "in", "n": "0"}, {"ac": 1}),
        _part("C1", "capacitor", {"a": "in", "b": "out"}, {"c": 159e-9}),
        _part("R1", "resistor", {"a": "out", "b": "0"}, {"r": 1_000}),
    ),
    # Gain 1 + 10k / 1k = 11, rails +/-12 V, 0.1 V input.
    "noninverting": _circuit(
        _part("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 12}),
        _part("V2", "vsource", {"p": "0", "n": "vee"}, {"dc": 12}),
        _part("V3", "vsource", {"p": "in", "n": "0"}, {"dc": 0.1}),
        _part("U1", "opamp", {"inp": "in", "inn": "fb", "out": "out", "vcc": "vcc", "vee": "vee"}, {}),
        _part("R1", "resistor", {"a": "out", "b": "fb"}, {"r": 10_000}),
        _part("R2", "resistor", {"a": "fb", "b": "0"}, {"r": 1_000}),
    ),
}
