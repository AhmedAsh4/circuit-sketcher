import pytest
from pydantic import TypeAdapter, ValidationError

from circuit_sketcher.graph.state import Decision, EditDecision, EditRecord, Proposal, merge_dicts


def _set_param(value=470):
    return {"op": "set_param", "component": "R1", "param": "r", "value": value}


def test_merge_dicts_returns_new_dict_and_leaves_inputs_unchanged():
    a = {"x": 1}
    b = {"y": 2}

    merged = merge_dicts(a, b)

    assert merged == {"x": 1, "y": 2}
    assert merged is not a
    assert merged is not b
    assert a == {"x": 1}
    assert b == {"y": 2}


def test_proposal_rejects_empty_ops():
    with pytest.raises(ValidationError):
        Proposal(ops=[], reason="none")


def test_proposal_rejects_seven_ops():
    ops = [_set_param() for _ in range(7)]

    with pytest.raises(ValidationError):
        Proposal(ops=ops, reason="too many")


def test_decision_parses_edit_union_member():
    decision = TypeAdapter(Decision).validate_python(
        {"type": "edit", "ops": [_set_param()]}
    )

    assert isinstance(decision, EditDecision)
    assert decision.ops[0].op == "set_param"


def test_edit_record_circuit_defaults_to_none():
    record = EditRecord(
        id="e1",
        ops=[],
        author="quickfix",
        reason="r",
        sim_id=None,
        accepted=False,
        ts=0.0,
    )

    assert record.circuit is None
