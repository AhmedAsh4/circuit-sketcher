"""measure(): the values ngspice returned, against each part's limit. Nothing is estimated."""
import pytest

from circuit_sketcher.circuit.measure import Measurement, measure
from circuit_sketcher.circuit.rules import check_rules
from circuit_sketcher.circuit.schema import Circuit
from circuit_sketcher.sim.parse import parse_raw_ascii, sim_result


def _led_op(fixture_text):
    return sim_result(parse_raw_ascii(fixture_text("led_op.raw"))).op


def test_no_op_means_no_measurements(led_circuit):
    assert measure(led_circuit, None) == []


def test_led_current_and_resistor_power(led_circuit, fixture_text):
    op = _led_op(fixture_text)
    got = measure(led_circuit, op)
    assert [(m.component, m.quantity, m.unit, m.limit) for m in got] == [
        ("R1", "power", "W", None), ("D1", "current", "A", 0.02)]
    power, current = got
    assert current.value == pytest.approx(op["@d_d1[id]"])
    assert power.value == pytest.approx((op["v(vcc)"] - op["v(n1)"]) ** 2 / 470)


def test_resistor_limit_is_its_power_rating(led_circuit_rated, fixture_text):
    [power] = [m for m in measure(led_circuit_rated, _led_op(fixture_text)) if m.quantity == "power"]
    assert power.limit == 0.25


def test_capacitor_voltage_and_limit():
    c = Circuit.model_validate({"schema_version": 1, "components": [
        {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 9}},
        {"id": "C1", "kind": "capacitor", "pins": {"a": "vcc", "b": "n1"}, "params": {"c": 1e-6}},
        {"id": "C2", "kind": "capacitor", "pins": {"a": "n1", "b": "0"}, "params": {"c": 1e-6},
         "rating": {"voltage_v": 6}}]})
    got = {m.component: m for m in measure(c, {"v(vcc)": 9.0, "v(n1)": 4.0})}
    assert got["C1"] == Measurement(component="C1", quantity="voltage", value=5.0, unit="V", limit=None)
    assert got["C2"] == Measurement(component="C2", quantity="voltage", value=4.0, unit="V", limit=6.0)


def test_opamp_output_voltage_has_no_limit(make):
    c = make([("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 5}),
              ("U1", "opamp", {"inp": "vcc", "inn": "out", "out": "out", "vcc": "vcc", "vee": "0"}, {})])
    [m] = measure(c, {"v(vcc)": 5.0, "v(out)": 4.9})
    assert (m.component, m.quantity, m.value, m.unit, m.limit) == ("U1", "voltage", 4.9, "V", None)


def test_a_value_the_sim_did_not_return_is_left_out(led_circuit):
    assert measure(led_circuit, {}) == []
    assert measure(led_circuit, {"v(vcc)": 9.0}) == []  # R1 needs both ends, D1 needs its current


def test_ground_counts_as_zero_volts(rc_circuit):
    got = {m.component: m.value for m in measure(rc_circuit, {"v(in)": 1.0, "v(out)": 0.5})}
    assert got == {"R1": pytest.approx(0.25 / 1000), "C1": 0.5}


def test_a_negative_current_is_reported_as_a_magnitude(led_circuit):
    op = {"v(vcc)": 9.0, "v(n1)": 2.0, "@d_d1[id]": -0.03}
    assert [m.value for m in measure(led_circuit, op) if m.quantity == "current"] == [0.03]


def test_rating_issues_come_from_measurements(led_circuit):
    op = {"v(vcc)": 9.0, "v(n1)": 2.0, "@d_d1[id]": 0.149}
    [issue] = check_rules(led_circuit, op)
    assert issue.code == "OVER_RATING_CURRENT" and issue.message == "D1 carries 0.149 A but its maximum is 0.02 A."


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_readings_are_dropped(bad):
    c = Circuit.model_validate({"schema_version": 1, "components": [
        {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 9}},
        {"id": "R1", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": 470},
         "rating": {"power_w": 0.25}},
        {"id": "D1", "kind": "led", "pins": {"a": "n1", "k": "0"}, "params": {"vf": 2.0, "if_max": 0.02}},
        {"id": "C1", "kind": "capacitor", "pins": {"a": "n1", "b": "0"}, "params": {"c": 1e-6},
         "rating": {"voltage_v": 6.0}},
        {"id": "U1", "kind": "opamp", "pins": {"inp": "vcc", "inn": "out", "out": "out", "vcc": "vcc", "vee": "0"},
         "params": {}},
    ]})
    op = {"v(vcc)": bad, "v(n1)": bad, "v(out)": bad, "@d_d1[id]": bad}
    assert measure(c, op) == []
    assert [i for i in check_rules(c, op) if i.code.startswith("OVER_RATING_")] == []
