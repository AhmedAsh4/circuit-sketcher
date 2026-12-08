"""The lab graph end to end on scripted models, an in-memory checkpointer and fake sims."""
import logging

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.serde import jsonplus
from langgraph.types import Command

from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuit.schema import Circuit
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from circuit_sketcher.graph.state import EditRecord
from tests.fakes import FIX_OPS, down_sim, proposal_message

LED_OK = "circuitjs/led_ok.xml"
LED_FAULT = "circuitjs/led_no_resistor.xml"
NO_OP = [{"op": "set_param", "component": "D1", "param": "vf", "value": 2.0}]


class RateLimited(Exception):
    """Stands in for a provider 429."""

    status_code = 429


def _start(lab, xml, cfg):
    return lab.invoke({"circuitjs": xml, "request": "fix"}, cfg)


def _errors(out):
    return [i.code for i in out["issues"] if i.severity == "error"]


def test_clean_circuit_ends_without_agent(lab, fixture_text, cfg):
    out = _start(lab, fixture_text(LED_OK), cfg)
    assert out["outcome"] == "Nothing to fix." and out["edits"][0].author == "user"
    assert out["edits"][0].circuit is not None and len(out["edits"]) == 1


def test_fault_pauses_for_approval_then_fixes(lab, fixture_text, cfg):
    first = _start(lab, fixture_text(LED_FAULT), cfg)
    assert first["__interrupt__"][0].value["proposal"]["ops"]
    assert first["__interrupt__"][0].value["issues"][0]["code"] == "LED_NO_RESISTOR"
    out = lab.invoke(Command(resume={"type": "approve"}), cfg)
    assert out["outcome"] == "Fixed and checked by simulation."
    assert _errors(out) == []
    assert out["edits"][-1].author == "quickfix" and out["edits"][-1].sim_id
    assert out["edits"][-1].accepted and len(out["edits"]) == 2


def test_reject_changes_nothing(lab, fixture_text, cfg):
    xml = fixture_text(LED_FAULT)
    _start(lab, xml, cfg)
    out = lab.invoke(Command(resume={"type": "reject"}), cfg)
    assert out["outcome"] == "You rejected the proposed fix."
    assert out["circuit"] == import_circuitjs(xml).circuit
    assert out["edits"][-1].author == "quickfix" and not out["edits"][-1].accepted
    assert out["edits"][-1].sim_id is None


def test_edit_decision_uses_edited_value(lab, fixture_text, cfg):
    _start(lab, fixture_text(LED_FAULT), cfg)
    edited = [{**FIX_OPS[0], "component": {**FIX_OPS[0]["component"], "params": {"r": "1000"}}}, FIX_OPS[1]]
    out = lab.invoke(Command(resume={"type": "edit", "ops": edited}), cfg)
    r2 = next(c for c in out["circuit"].components if c.id == "R2")
    assert r2.params["r"] == 1000
    assert out["edits"][-1].ops[0].component.params["r"] == 1000
    assert out["outcome"] == "Fixed and checked by simulation."


def test_failing_fix_retries_then_stops(make_lab, fixture_text, cfg):
    lab = make_lab([proposal_message(NO_OP, call_id=f"p{i}") for i in range(3)])
    result = _start(lab, fixture_text(LED_FAULT), cfg)
    interrupts = 0
    while "__interrupt__" in result:
        interrupts += 1
        result = lab.invoke(Command(resume={"type": "approve"}), cfg)
    assert interrupts == 3
    assert result["outcome"] == "The fix did not clear every error after 3 tries."
    assert [e.author for e in result["edits"]] == ["user", "quickfix", "quickfix", "quickfix"]


def test_sim_down_is_unverified(make_lab, fixture_text, cfg):
    lab = make_lab(sim=down_sim)
    _start(lab, fixture_text(LED_FAULT), cfg)
    out = lab.invoke(Command(resume={"type": "approve"}), cfg)
    assert out["outcome"] == "Not verified: the simulator is unavailable."
    assert out["edits"][-1].author == "quickfix" and out["edits"][-1].sim_id is None


def test_model_busy_outcome(make_lab, fixture_text, cfg):
    lab = make_lab([RateLimited("primary")], fallback=[RateLimited("fallback")])
    out = _start(lab, fixture_text(LED_FAULT), cfg)
    assert "__interrupt__" not in out
    assert out["outcome"] == "The model is busy right now. Try again in a minute."
    assert [e.author for e in out["edits"]] == ["user"]


def test_no_proposal_outcome(make_lab, fixture_text, cfg):
    calls = [_check_call(f"c{i}") for i in range(7)]  # never answers within the call limit
    out = _start(make_lab(calls), fixture_text(LED_FAULT), cfg)
    assert out["outcome"] == "No valid fix was found."


@pytest.mark.parametrize("ops", [
    [{"op": "remove_component", "component": "R9"}],
    [{"op": "add_component", "component": {"id": "D1", "kind": "resistor",
                                           "pins": {"a": "n1", "b": "0"}, "params": {"r": "470"}}}],
], ids=["unknown-part", "duplicate-id"])
def test_proposal_that_does_not_apply_is_never_shown(make_lab, fixture_text, cfg, ops):
    out = _start(make_lab([proposal_message(ops=ops)]), fixture_text(LED_FAULT), cfg)
    assert "__interrupt__" not in out
    assert out["outcome"] == "No valid fix was found."
    assert [e.author for e in out["edits"]] == ["user"]


def _check_call(call_id):
    return AIMessage(content="", tool_calls=[{"name": "check_edits", "args": {"ops": FIX_OPS}, "id": call_id}])


def test_user_edit_snapshot_between_runs(lab, fixture_text, cfg):
    xml = fixture_text(LED_OK)
    _start(lab, xml, cfg)
    changed = xml.replace('r="470"', 'r="1000"')
    out = _start(lab, changed, cfg)
    assert [e.author for e in out["edits"]] == ["user", "user"]
    assert out["edits"][-1].circuit == import_circuitjs(changed).circuit
    assert out["circuit"] == import_circuitjs(changed).circuit
    assert out["outcome"] == "Nothing to fix."


def test_unchanged_canvas_keeps_thread_ids(lab, fixture_text, cfg):
    _start(lab, fixture_text(LED_FAULT), cfg)
    fixed = lab.invoke(Command(resume={"type": "approve"}), cfg)
    canvas = export_circuitjs(fixed["circuit"])
    assert netlist_match(import_circuitjs(canvas).circuit, fixed["circuit"])
    out = _start(lab, canvas, cfg)
    assert len(out["edits"]) == len(fixed["edits"])
    assert out["circuit"] == fixed["circuit"]
    assert "R2" in [c.id for c in out["circuit"].components]
    assert out["outcome"] == "Nothing to fix."


def test_import_error_ends_the_run(lab, cfg):
    out = _start(lab, "<not a circuit", cfg)
    assert out["outcome"].startswith("not a CircuitJS circuit")
    assert "edits" not in out or out["edits"] == []


def test_custom_events_carry_issues_and_the_new_canvas(lab, fixture_text, cfg):
    events = list(lab.stream({"circuitjs": fixture_text(LED_FAULT), "request": "fix"}, cfg, stream_mode="custom"))
    assert events[0]["type"] == "issues" and events[0]["issues"][0]["code"] == "LED_NO_RESISTOR"
    events = list(lab.stream(Command(resume={"type": "approve"}), cfg, stream_mode="custom"))
    canvas = [e for e in events if e["type"] == "canvas_update"]
    assert len(canvas) == 1
    drawn = import_circuitjs(canvas[0]["circuitjs"]).circuit
    assert [c.kind for c in drawn.components].count("resistor") == 1
    assert events[-1] == {"type": "issues", "issues": []}


def test_checkpoint_round_trip_keeps_types_without_warnings(lab, fixture_text, cfg, caplog, monkeypatch):
    monkeypatch.setattr(jsonplus, "_warned_unregistered_types", set())
    monkeypatch.setattr(jsonplus, "_warned_blocked_types", set())
    with caplog.at_level(logging.WARNING, logger="langgraph"):
        _start(lab, fixture_text(LED_FAULT), cfg)
        out = lab.invoke(Command(resume={"type": "approve"}), cfg)
    assert [r.getMessage() for r in caplog.records if "eserializ" in r.getMessage()] == []
    assert type(out["circuit"]) is Circuit
    assert all(type(e) is EditRecord for e in out["edits"])
    assert type(lab.get_state(cfg).values["sims"][out["edits"][-1].sim_id]).__name__ == "SimSummary"


def test_dev_graph_needs_the_model_env_only_when_called(monkeypatch):
    import circuit_sketcher.graph.graph as graph_module
    monkeypatch.delenv("QUICKFIX_MODEL", raising=False)
    monkeypatch.delenv("FALLBACK_MODEL", raising=False)
    graph_module.dev_graph.cache_clear()
    with pytest.raises(RuntimeError, match="QUICKFIX_MODEL"):
        graph_module.dev_graph()


def _explanation(lab, cfg):
    return lab.get_state(cfg).values["messages"][-1].text


def test_explain_model_reply_is_the_explanation(make_lab, fixture_text, cfg):
    from tests.fakes import ScriptedChatModel
    lab = make_lab(explain=ScriptedChatModel(responses=[AIMessage("R2 now limits the LED current.")]))
    _start(lab, fixture_text(LED_FAULT), cfg)
    lab.invoke(Command(resume={"type": "approve"}), cfg)
    assert _explanation(lab, cfg) == "Fixed and checked by simulation. R2 now limits the LED current."


def test_failing_explain_model_falls_back_to_the_template(make_lab, fixture_text, cfg):
    from tests.fakes import ScriptedChatModel
    lab = make_lab(explain=ScriptedChatModel(responses=[RateLimited("explain")]))
    _start(lab, fixture_text(LED_FAULT), cfg)
    out = lab.invoke(Command(resume={"type": "approve"}), cfg)
    text = _explanation(lab, cfg)
    assert text.startswith(out["outcome"]) and "R2" in text and "D1" in text


def test_explain_model_cannot_call_an_unverified_fix_fixed(make_lab, fixture_text, cfg):
    from tests.fakes import ScriptedChatModel
    lab = make_lab(sim=down_sim, explain=ScriptedChatModel(responses=[AIMessage("Fixed! The LED works now.")]))
    _start(lab, fixture_text(LED_FAULT), cfg)
    lab.invoke(Command(resume={"type": "approve"}), cfg)
    text = _explanation(lab, cfg)
    assert text.startswith("Not verified: the simulator is unavailable.")


def test_explain_reply_that_already_states_the_outcome_is_not_doubled(make_lab, fixture_text, cfg):
    from tests.fakes import ScriptedChatModel
    reply = "Fixed and checked by simulation. R2 now limits the LED current."
    lab = make_lab(explain=ScriptedChatModel(responses=[AIMessage(reply)]))
    _start(lab, fixture_text(LED_FAULT), cfg)
    lab.invoke(Command(resume={"type": "approve"}), cfg)
    assert _explanation(lab, cfg) == reply
