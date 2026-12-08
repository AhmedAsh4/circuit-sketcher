"""Verify an edited circuit: one check, a verdict, and a SimSummary under a new sim_id."""
import uuid
from collections.abc import Callable
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from ...check import check_circuit
from ...circuit.schema import Circuit, Issue
from ...sim.parse import SimResult
from ..state import SimSummary, Verdict, merge_dicts


class VerifyState(TypedDict, total=False):
    circuit: Circuit
    issues: list[Issue]
    sims: Annotated[dict[str, SimSummary], merge_dicts]
    verdict: Verdict | None
    sim_id: str | None
    unsupported_nodes: frozenset[str]


def verdict_of(issues: list[Issue], sim_ok: bool) -> Verdict:
    """`fail` while an error remains, `pass` when the sim ran clean, else `unverified`."""
    if any(i.severity == "error" for i in issues):
        return "fail"
    return "pass" if sim_ok else "unverified"


def build_verify(sim: Callable[[Circuit], SimResult] | None) -> CompiledStateGraph:
    def run_check(state: VerifyState) -> dict:
        result = check_circuit(state["circuit"], state.get("unsupported_nodes", frozenset()), sim)
        sim_id = uuid.uuid4().hex
        summary = SimSummary(ok=result.sim_ok, error=result.sim_error,
                             issue_codes=[i.code for i in result.issues])
        return {"issues": result.issues, "verdict": verdict_of(result.issues, result.sim_ok),
                "sim_id": sim_id, "sims": {sim_id: summary}}

    graph = StateGraph(VerifyState)
    graph.add_node("run_check", run_check)
    graph.add_edge(START, "run_check")
    graph.add_edge("run_check", END)
    return graph.compile()
