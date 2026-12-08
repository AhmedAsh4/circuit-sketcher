"""Tests for the agent's tools.

ToolRuntime is built directly (`ToolRuntime(state=..., context=LabContext(...), ...)`) and passed
as the `runtime` key of `tool.invoke`; no one-step create_agent was needed.
"""
import json

import pytest
from langchain.tools import ToolRuntime

from circuit_sketcher.circuit.edits import ReconnectPin, RemoveComponent, SetParam
from circuit_sketcher.sim.parse import SimResult
from circuit_sketcher.tools.check import LabContext, check_edits
from circuit_sketcher.tools.snap import snap, snap_to_series


def _invoke(circuit, ops, sim=None):
    rt = ToolRuntime(state={}, context=LabContext(circuit=circuit, sim=sim), config={},
                     stream_writer=lambda _: None, tool_call_id="t1", store=None)
    return check_edits.invoke({"ops": ops, "runtime": rt})


def _dump(ops):
    return [o.model_dump(mode="json") for o in ops]


def test_check_edits_reports_issues_of_edited_circuit(led_circuit):
    # Removing R1 alone only leaves floating nodes; LED_NO_RESISTOR needs the LED across the source.
    ops = _dump([RemoveComponent(component="R1"), ReconnectPin(component="D1", pin="a", node="vcc")])
    out = json.loads(_invoke(led_circuit, ops))
    assert "LED_NO_RESISTOR" in [i["code"] for i in out["issues"]]
    assert set(out["issues"][0]) == {"code", "components", "message"}
    assert out["sim_ok"] is False


def test_check_edits_output_is_compact(led_circuit):
    raw = _invoke(led_circuit, _dump([RemoveComponent(component="R1")]))
    assert ", " not in raw and ": " not in raw


def test_check_edits_does_not_mutate_context_circuit(led_circuit):
    before = led_circuit.model_dump()
    _invoke(led_circuit, _dump([RemoveComponent(component="R1")]))
    assert led_circuit.model_dump() == before


def test_unknown_component_gives_error_with_op_index(led_circuit):
    out = json.loads(_invoke(led_circuit, _dump([RemoveComponent(component="R9")])))
    assert out["op_index"] == 0 and "R9" in out["error"]


def test_error_names_the_failing_op(led_circuit):
    ops = _dump([SetParam(component="R1", param="r", value="1k"), RemoveComponent(component="R9")])
    assert json.loads(_invoke(led_circuit, ops))["op_index"] == 1


def test_engineering_value_passes(led_circuit):
    out = json.loads(_invoke(led_circuit, _dump([SetParam(component="R1", param="r", value="4k7")])))
    assert "error" not in out and "issues" in out


def test_bad_value_is_an_error_not_an_exception(led_circuit):
    out = json.loads(_invoke(led_circuit, _dump([SetParam(component="R1", param="r", value="abc")])))
    assert out["op_index"] == 0 and out["error"]


def test_malformed_op_is_an_error_not_an_exception(led_circuit):
    out = json.loads(_invoke(led_circuit, [{"op": "explode"}, {"op": "remove_component", "component": "R1"}]))
    assert out["op_index"] == 0 and out["error"]


def test_malformed_later_op_names_its_index(led_circuit):
    out = json.loads(_invoke(led_circuit, [{"op": "remove_component", "component": "R1"}, "add R2"]))
    assert out["op_index"] == 1 and out["error"]


def test_context_sim_is_used_when_present(led_circuit):
    seen = []

    def sim(c):
        seen.append(c)
        return SimResult(op={}, ac=None, tran=None)

    out = json.loads(_invoke(led_circuit, _dump([SetParam(component="R1", param="r", value="1k")]), sim=sim))
    assert len(seen) == 1 and out["sim_ok"] is True


@pytest.mark.parametrize("value,series,expected", [(4600, "E24", 4700), (470, "E12", 470), (4600, "E12", 4700)])
def test_snap(value, series, expected):
    assert snap(value, series) == expected


def test_snap_across_decades():
    assert snap(0.0000101, "E12") == pytest.approx(1e-5)
    assert snap(98_000, "E12") == pytest.approx(100_000)


@pytest.mark.parametrize("bad", [0, -5, 0.0])
def test_snap_rejects_non_positive(bad):
    with pytest.raises(ValueError):
        snap(bad, "E24")


def test_snap_rejects_unknown_series():
    with pytest.raises(ValueError):
        snap(100, "E96")


def test_snap_tool_defaults_to_e24():
    assert snap_to_series.invoke({"value": 4600}) == 4700
