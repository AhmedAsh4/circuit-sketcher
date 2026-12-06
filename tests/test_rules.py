import copy

from circuit_sketcher.circuit.rules import check_rules
from circuit_sketcher.circuit.schema import Circuit
from tests.conftest import LED


def codes(c, op=None):
    return [i.code for i in check_rules(c, op)]


def triples(c, op=None):
    """(code, components, nodes): the parts and nodes a marker is drawn on."""
    return [(i.code, i.components, i.nodes) for i in check_rules(c, op)]


def circuit(**extra):
    return Circuit.model_validate({**copy.deepcopy(LED), **extra})


def test_clean_led_has_no_issues(led_circuit):
    assert codes(led_circuit) == []


def test_led_across_source(make):
    c = make([("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 9}), ("D1", "led", {"a": "vcc", "k": "0"}, {"vf": 2, "if_max": 0.02})])
    assert triples(c) == [("LED_NO_RESISTOR", ("D1",), ("0", "vcc"))]
    assert "V1" in check_rules(c)[0].message


def test_island_without_ground_flags_every_node(make):
    c = make([("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 5}), ("R1", "resistor", {"a": "vcc", "b": "0"}, {"r": 1000}),
              ("R2", "resistor", {"a": "x", "b": "y"}, {"r": 1000}), ("R3", "resistor", {"a": "y", "b": "x"}, {"r": 1000})])
    assert triples(c) == [("FLOATING_NODE", ("R2", "R3"), ("x",)), ("FLOATING_NODE", ("R2", "R3"), ("y",))]


def test_part_wired_only_to_itself_is_one_issue_per_node(make):
    c = make([("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 5}), ("R1", "resistor", {"a": "vcc", "b": "0"}, {"r": 1000}),
              ("R2", "resistor", {"a": "x", "b": "y"}, {"r": 1000})])
    assert triples(c) == [("FLOATING_NODE", ("R2",), ("x",)), ("FLOATING_NODE", ("R2",), ("y",))]


def test_dangling_pin_is_a_floating_node(led_circuit):
    c = circuit(components=[*LED["components"], {"id": "R2", "kind": "resistor", "pins": {"a": "n1", "b": "f1"}, "params": {"r": 100}}])
    assert triples(c) == [("FLOATING_NODE", ("R2",), ("f1",))]


def test_no_ground(make):
    c = make([("V1", "vsource", {"p": "a", "n": "b"}, {"dc": 5}), ("R1", "resistor", {"a": "a", "b": "b"}, {"r": 1000})])
    assert triples(c) == [("NO_GROUND", (), ())]


def test_short_through_inductor(make):
    c = make([("V1", "vsource", {"p": "a", "n": "0"}, {"dc": 5}), ("L1", "inductor", {"a": "a", "b": "0"}, {"l": 1e-3})])
    assert triples(c) == [("SHORT_SOURCE", ("V1",), ("0", "a"))]


def test_short_through_closed_switch_but_not_open_switch(make):
    def build(closed):
        return make([("V1", "vsource", {"p": "a", "n": "0"}, {"dc": 5}), ("S1", "switch", {"a": "a", "b": "0"}, {"closed": closed})])
    assert triples(build(True)) == [("SHORT_SOURCE", ("V1",), ("0", "a"))]
    assert triples(build(False)) == []


def test_source_with_both_pins_on_one_node(make):
    c = make([("V1", "vsource", {"p": "a", "n": "a"}, {"dc": 5}), ("R1", "resistor", {"a": "a", "b": "0"}, {"r": 1000})])
    assert triples(c) == [("SHORT_SOURCE", ("V1",), ("a",))]


def test_power_rating_needs_op():
    c = circuit(components=[
        {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 9}},
        {"id": "R1", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": 47}, "rating": {"power_w": 0.125}},
        {"id": "D1", "kind": "led", "pins": {"a": "n1", "k": "0"}, "params": {"vf": 2, "if_max": 0.02}}])
    op = {"v(vcc)": 9.0, "v(n1)": 2.0, "@d_d1[id]": 0.149}
    assert triples(c) == []
    assert triples(c, op) == [("OVER_RATING_CURRENT", ("D1",), ("0", "n1")),
                              ("OVER_RATING_POWER", ("R1",), ("n1", "vcc"))]


def test_within_ratings_gives_no_rating_issues(led_circuit):
    op = {"v(vcc)": 9.0, "v(n1)": 2.05, "@d_d1[id]": 0.0148}
    assert codes(led_circuit, op) == []


def test_capacitor_over_voltage():
    c = circuit(components=[
        {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 9}},
        {"id": "R1", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": 100}},
        {"id": "C1", "kind": "capacitor", "pins": {"a": "n1", "b": "0"}, "params": {"c": 1e-6}, "rating": {"voltage_v": 6}}])
    assert triples(c, {"v(vcc)": 9.0, "v(n1)": 5.0}) == []
    assert triples(c, {"v(vcc)": 9.0, "v(n1)": 9.0}) == [("OVER_RATING_VOLTAGE", ("C1",), ("0", "n1"))]


def test_opamp_input_floating_replaces_floating_node(make):
    c = make([("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 5}), ("V2", "vsource", {"p": "0", "n": "vee"}, {"dc": 5}),
              ("U1", "opamp", {"inp": "f1", "inn": "o", "out": "o", "vcc": "vcc", "vee": "vee"}, {})])
    assert triples(c) == [("OPAMP_INPUT_FLOATING", ("U1",), ("f1",))]


def test_unsupported_part_is_a_warning():
    c = circuit(unsupported=["transformer T1"])
    assert triples(c) == [("UNSUPPORTED_PART", (), ())]
    [i] = check_rules(c)
    assert i.severity == "warning" and "transformer T1" in i.message


def test_coords_are_the_layout_box_midpoint():
    c = circuit(components=[LED["components"][0], {"id": "D1", "kind": "led", "pins": {"a": "vcc", "k": "0"}, "params": {"vf": 2, "if_max": 0.02}}],
                layout={"D1": {"x1": 100, "y1": 200, "x2": 140, "y2": 220}})
    [i] = check_rules(c)
    assert i.coords == ((120, 210),)


def test_issues_are_sorted_by_code_then_components(make):
    c = make([("V1", "vsource", {"p": "a", "n": "b"}, {"dc": 5}), ("R2", "resistor", {"a": "a", "b": "f2"}, {"r": 10}),
              ("R1", "resistor", {"a": "b", "b": "f1"}, {"r": 10})])
    issues = check_rules(c)
    assert [(i.code, i.components) for i in issues] == sorted((i.code, i.components) for i in issues)
    assert [i.code for i in issues][0] == "FLOATING_NODE" and issues[-1].code == "NO_GROUND"


def test_messages_have_no_em_dashes(make):
    c = make([("V1", "vsource", {"p": "a", "n": "a"}, {"dc": 5}), ("D1", "led", {"a": "a", "k": "x"}, {"vf": 2, "if_max": 0.02})])
    assert all("—" not in i.message for i in check_rules(c))


def test_every_issue_has_coords_when_layout_present():
    from circuit_sketcher.circuit.schema import Box
    from evals.generators.faults import generate_faults

    for example in generate_faults(50, seed=7):
        c = example.circuit
        layout = {comp.id: Box(x1=96 * k, y1=0, x2=96 * k, y2=64) for k, comp in enumerate(c.components)}
        c = c.model_copy(update={"layout": layout})
        for issue in check_rules(c):
            if issue.components:
                assert len(issue.coords) == len(issue.components), (example.id, issue)


def test_hidden_source_is_not_reported(make):
    c = make([("V1", "vsource", {"p": "a", "n": "0"}, {"dc": 5}), ("R1", "resistor", {"a": "a", "b": "0"}, {"r": 1000}),
              ("V2", "vsource", {"p": "a", "n": "a"}, {"dc": 1}), ("V3", "vsource", {"p": "lonely", "n": "x"}, {"dc": 1})])
    assert {i.code for i in check_rules(c)} == {"SHORT_SOURCE", "FLOATING_NODE"}
    assert triples(c.model_copy(update={"hidden": ("V2", "V3")})) == []
