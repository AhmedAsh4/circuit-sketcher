import copy

from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuit.schema import Circuit
from circuit_sketcher.circuit.spice_import import parse_spice_netlist
from tests.conftest import LED


def variant(**changes):
    """The LED circuit with some components replaced, keyed by id."""
    d = copy.deepcopy(LED)
    d["components"] = [{**c, **changes.get(c["id"], {})} for c in d["components"]]
    return Circuit.model_validate(d)


def test_renamed_nodes_and_ids_still_match(led_circuit):
    other = Circuit.model_validate({"schema_version": 1, "components": [
        {"id": "V9", "kind": "vsource", "pins": {"p": "top", "n": "0"}, "params": {"dc": 9}},
        {"id": "R7", "kind": "resistor", "pins": {"a": "top", "b": "mid"}, "params": {"r": 470}},
        {"id": "D3", "kind": "led", "pins": {"a": "mid", "k": "0"}, "params": {"vf": 2.0, "if_max": 0.02}},
    ]})
    assert netlist_match(led_circuit, other)


def test_different_value_does_not_match(led_circuit):
    assert not netlist_match(led_circuit, variant(R1={"params": {"r": 4700}}))


def test_value_tolerance_is_relative(led_circuit):
    assert netlist_match(led_circuit, variant(R1={"params": {"r": 473}}))          # 0.64 percent
    assert not netlist_match(led_circuit, variant(R1={"params": {"r": 480}}))      # 2.1 percent
    assert netlist_match(led_circuit, variant(R1={"params": {"r": 480}}), value_rel_tol=0.05)


def test_reversed_led_does_not_match(led_circuit):
    assert not netlist_match(led_circuit, variant(D1={"pins": {"a": "0", "k": "n1"}}))


def test_resistor_pins_are_interchangeable(led_circuit):
    assert netlist_match(led_circuit, variant(R1={"pins": {"a": "n1", "b": "vcc"}}))


def test_different_kind_does_not_match(led_circuit):
    assert not netlist_match(led_circuit, variant(R1={"kind": "inductor", "params": {"l": 470}}))


def test_bjt_pin_roles_matter(make):
    def build(pins):
        return make([("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 5}),
                     ("R1", "resistor", {"a": "vcc", "b": "col"}, {"r": 1000}),
                     ("R2", "resistor", {"a": "vcc", "b": "base"}, {"r": 100000}),
                     ("Q1", "npn", pins, {})])
    normal = {"c": "col", "b": "base", "e": "0"}
    swapped = {"c": "0", "b": "base", "e": "col"}
    assert netlist_match(build(normal), build(normal))
    assert not netlist_match(build(normal), build(swapped))


def test_which_node_is_ground_matters(make):
    grounded = make([("V1", "vsource", {"p": "a", "n": "0"}, {"dc": 5}), ("R1", "resistor", {"a": "a", "b": "b"}, {"r": 100}),
                     ("R2", "resistor", {"a": "b", "b": "0"}, {"r": 100})])
    floating = make([("V1", "vsource", {"p": "a", "n": "c"}, {"dc": 5}), ("R1", "resistor", {"a": "a", "b": "b"}, {"r": 100}),
                     ("R2", "resistor", {"a": "b", "b": "c"}, {"r": 100})])
    assert not netlist_match(grounded, floating)


def test_a_part_shorted_to_itself_is_not_an_open_part(make):
    shorted = make([("V1", "vsource", {"p": "a", "n": "0"}, {"dc": 5}), ("R1", "resistor", {"a": "a", "b": "a"}, {"r": 100})])
    open_part = make([("V1", "vsource", {"p": "a", "n": "0"}, {"dc": 5}), ("R1", "resistor", {"a": "a", "b": "b"}, {"r": 100})])
    assert not netlist_match(shorted, open_part)


def test_parsed_spice_matches_the_rc_fixture(rc_circuit):
    parsed = parse_spice_netlist("R1 in out 1k\nC1 out 0 159n\nV1 in 0 AC 1\n.end")
    assert netlist_match(parsed, rc_circuit)
