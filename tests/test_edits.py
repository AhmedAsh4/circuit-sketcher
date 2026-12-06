import pytest

from circuit_sketcher.circuit.edits import (
    AddComponent, EditError, ReconnectPin, RemoveComponent, SetParam, apply_edits,
)


def test_add_resistor_and_reconnect(led_circuit):
    new = apply_edits(led_circuit, [
        RemoveComponent(component="R1"),
        AddComponent(component={"id": "R2", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": "1k"}}),
    ])
    assert new.component("R2").params["r"] == 1000.0
    assert "R1" not in {c.id for c in new.components}
    assert "R1" in {c.id for c in led_circuit.components}  # original untouched


def test_set_param_parses_value(led_circuit):
    assert apply_edits(led_circuit, [SetParam(component="R1", param="r", value="4k7")]).component("R1").params["r"] == 4700.0


def test_reconnect_pin(led_circuit):
    new = apply_edits(led_circuit, [ReconnectPin(component="D1", pin="a", node="vcc")])
    assert new.component("D1").pins["a"] == "vcc"
    assert led_circuit.component("D1").pins["a"] == "n1"


def test_errors_name_the_op(led_circuit):
    with pytest.raises(EditError) as e:
        apply_edits(led_circuit, [SetParam(component="R1", param="r", value="1k"), ReconnectPin(component="X9", pin="a", node="n1")])
    assert e.value.op_index == 1


def test_invalid_result_rejected(led_circuit):
    with pytest.raises(EditError):
        apply_edits(led_circuit, [SetParam(component="R1", param="r", value=-1)])


def test_remove_drops_layout_entry(led_circuit):
    from circuit_sketcher.circuit.schema import Circuit
    laid_out = Circuit.model_validate({**led_circuit.model_dump(), "layout": {"R1": {"x1": 0, "y1": 0, "x2": 1, "y2": 0}}})
    assert apply_edits(laid_out, [RemoveComponent(component="R1")]).layout == {}


def test_switch_toggle(make):
    c = make([("V1","vsource",{"p":"a","n":"0"},{"dc":5}), ("S1","switch",{"a":"a","b":"b"},{"closed": False}),
              ("R1","resistor",{"a":"b","b":"0"},{"r":1000})])
    assert apply_edits(c, [SetParam(component="S1", param="closed", value=True)]).component("S1").params["closed"] is True

def test_bool_on_numeric_param_rejected(led_circuit):
    with pytest.raises(EditError):
        apply_edits(led_circuit, [SetParam(component="R1", param="r", value=True)])

def test_number_on_closed_rejected(make):
    c = make([("V1","vsource",{"p":"a","n":"0"},{"dc":5}), ("S1","switch",{"a":"a","b":"0"},{"closed": False})])
    with pytest.raises(EditError):
        apply_edits(c, [SetParam(component="S1", param="closed", value=1.0)])
