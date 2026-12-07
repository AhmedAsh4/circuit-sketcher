"""The lab graph: import, snapshot, check, propose a fix, ask the user, apply, verify, explain."""
import functools
import logging
import time
import uuid
from collections.abc import Callable
from importlib import resources
from typing import Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.config import get_stream_writer
from langgraph.constants import TAG_NOSTREAM
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from pydantic import TypeAdapter

from ..agents.models import ModelBusy, fallback_model, primary_model
from ..agents.quickfix import build_quickfix, run_quickfix
from ..check import check_circuit
from ..circuit.edits import AddComponent, EditError, EditOp, ReconnectPin, RemoveComponent, SetParam, apply_edits
from ..circuit.match import netlist_match
from ..circuit.netlist import Op
from ..circuit.schema import Circuit, Issue
from ..circuitjs.xml_export import export_circuitjs
from ..circuitjs.xml_import import CircuitJSImportError, import_circuitjs
from ..feedback import record_feedback
from ..sim.client import simulate
from ..sim.parse import SimResult
from .state import (
    Decision, EditDecision, EditRecord, LabInput, LabOutput, LabState, Proposal, Reject, SimSummary,
)
from .subgraphs.verify import build_verify

logger = logging.getLogger(__name__)

MAX_ROUNDS = 3
BUSY = "The model is busy right now. Try again in a minute."
NO_FIX = "No valid fix was found."
REJECTED = "You rejected the proposed fix."
GAVE_UP = f"The fix did not clear every error after {MAX_ROUNDS} tries."
UNVERIFIED = "Not verified: the simulator is unavailable."
FIXED = "Fixed and checked by simulation."
NOTHING = "Nothing to fix."
NOT_APPLIED = "The fix could not be applied: {reason}"

Sim = Callable[[Circuit], SimResult] | None
_DECISION = TypeAdapter(Decision)
# Pydantic models the lab keeps in checkpoints. Nested models are stored inside their parent's dump.
_STATE_MODELS = (Circuit, Issue, EditRecord, Proposal, SimSummary)


class _GraphState(LabState, total=False):
    """LabState plus the keys that only live inside one run. None of them reach LabOutput."""
    circuitjs: str
    request: str
    candidate: Circuit | None
    candidate_unsupported: frozenset[str]
    unsupported_nodes: frozenset[str]
    initial_issues: list[Issue]
    edits_at_check: int


def lab_serde() -> JsonPlusSerializer:
    """A checkpoint serializer that loads the lab's state models without the unregistered-type warning."""
    return JsonPlusSerializer(allowed_msgpack_modules=[(m.__module__, m.__name__) for m in _STATE_MODELS])


def _new_id() -> str:
    return uuid.uuid4().hex


def _errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.severity == "error"]


def _dump(issues: list[Issue]) -> list[dict]:
    return [i.model_dump(mode="json") for i in issues]


def _emit_issues(issues: list[Issue]) -> None:
    get_stream_writer()({"type": "issues", "issues": _dump(issues)})


def _quickfix_record(proposal: Proposal, accepted: bool, sim_id: str | None) -> EditRecord:
    return EditRecord(id=_new_id(), ops=list(proposal.ops), author="quickfix", reason=proposal.reason,
                      sim_id=sim_id, accepted=accepted, ts=time.time())


def _failure(state: _GraphState) -> str | None:
    """What the last verify left behind, for the next Quick Fix round. None on the first round."""
    if state["rounds"] == 0:
        return None
    codes = ", ".join(sorted({i.code for i in _errors(state["issues"])}))
    return f"these errors remain after the last fix: {codes}"


def _ingest(state: _GraphState) -> dict:
    try:
        imported = import_circuitjs(state["circuitjs"])
    except CircuitJSImportError as err:
        return {"candidate": None, "outcome": str(err)}
    # outcome is reset here, since explain only fills it when it is empty.
    return {"candidate": imported.circuit, "candidate_unsupported": imported.unsupported_nodes, "outcome": None}


def _route_after_ingest(state: _GraphState) -> str:
    return END if state.get("candidate") is None else "snapshot_user_edits"


def _snapshot_user_edits(state: _GraphState) -> dict:
    """C9: a changed canvas becomes a user EditRecord. An unchanged one keeps the thread's IDs."""
    candidate, current = state["candidate"], state.get("circuit")
    if current is not None and netlist_match(candidate, current):
        return {}
    record = EditRecord(id=_new_id(), ops=[], author="user", reason="", sim_id=None, accepted=True,
                        ts=time.time(), circuit=candidate)
    return {"circuit": candidate, "unsupported_nodes": state.get("candidate_unsupported", frozenset()),
            "edits": [record]}


def _check_node(sim: Sim) -> Callable[[_GraphState], dict]:
    def check(state: _GraphState) -> dict:
        issues = check_circuit(state["circuit"], state.get("unsupported_nodes", frozenset()), sim).issues
        _emit_issues(issues)
        return {"issues": issues, "initial_issues": issues, "rounds": 0, "proposal": None, "verdict": None,
                "edits_at_check": len(state.get("edits", []))}
    return check


def _route(state: _GraphState) -> str:
    return "quickfix" if _errors(state["issues"]) else "explain"


def _applies(circuit: Circuit, proposal: Proposal) -> bool:
    """True when every op applies to a copy of `circuit`. A schema-valid Proposal can still name a
    part that is not there, so no one is shown a fix before this passes."""
    try:
        apply_edits(circuit, proposal.ops)
    except EditError:
        logger.info("quickfix proposal does not apply", exc_info=True)
        return False
    return True


def _quickfix_node(agent, sim: Sim) -> Callable[[_GraphState], dict]:
    def quickfix(state: _GraphState) -> dict:
        rounds = state["rounds"] + 1
        try:
            proposal = run_quickfix(agent, state["circuit"], state["issues"], _failure(state), sim)
        except ModelBusy:
            return {"rounds": rounds, "proposal": None, "outcome": BUSY}
        if proposal is None or not _applies(state["circuit"], proposal):
            return {"rounds": rounds, "proposal": None, "outcome": NO_FIX}
        return {"rounds": rounds, "proposal": proposal}
    return quickfix


def _route_after_quickfix(state: _GraphState) -> str:
    return "approve" if state.get("proposal") is not None else "explain"


def _approve(state: _GraphState) -> Command[Literal["apply_edits", "explain"]]:
    # Nothing runs before interrupt(): the node starts over when the run resumes.
    proposal = state["proposal"]
    answer = interrupt({"proposal": proposal.model_dump(mode="json"), "issues": _dump(state["issues"])})
    decision = _DECISION.validate_python(answer)
    if isinstance(decision, Reject):
        record = _quickfix_record(proposal, accepted=False, sim_id=None)
        return Command(goto="explain", update={"edits": [record], "outcome": REJECTED})
    if isinstance(decision, EditDecision):
        proposal = proposal.model_copy(update={"ops": list(decision.ops)})
    return Command(goto="apply_edits", update={"proposal": proposal})


def _apply_edits(state: _GraphState) -> Command[Literal["verify", "explain"]]:
    try:
        edited = apply_edits(state["circuit"], state["proposal"].ops)
    except EditError as err:
        return Command(goto="explain", update={"outcome": NOT_APPLIED.format(reason=err.reason)})
    get_stream_writer()({"type": "canvas_update", "circuitjs": export_circuitjs(edited)})
    return Command(goto="verify", update={"circuit": edited})


def _verify_node(sim: Sim) -> Callable[[_GraphState], dict]:
    subgraph = build_verify(sim)

    def verify(state: _GraphState, config: RunnableConfig) -> dict:
        out = subgraph.invoke({"circuit": state["circuit"], "sims": {},
                               "unsupported_nodes": state.get("unsupported_nodes", frozenset())})
        verdict = out["verdict"]
        record = _quickfix_record(state["proposal"], accepted=True,
                                  sim_id=None if verdict == "unverified" else out["sim_id"])
        _emit_issues(out["issues"])
        # The API names the run it starts, but a node's own config no longer carries run_id.
        record_feedback(config.get("configurable", {}).get("root_run_id"), verdict,
                        {i.code for i in _errors(state.get("initial_issues", []))}, out["issues"])
        update = {"issues": out["issues"], "sims": out["sims"], "verdict": verdict, "edits": [record]}
        if verdict == "unverified":
            update["outcome"] = UNVERIFIED
        elif verdict == "fail" and state["rounds"] >= MAX_ROUNDS:
            update["outcome"] = GAVE_UP
        return update
    return verify


def _route_after_verify(state: _GraphState) -> str:
    return "quickfix" if state["verdict"] == "fail" and state["rounds"] < MAX_ROUNDS else "explain"


def _describe(op: EditOp) -> str:
    match op:
        case AddComponent():
            return f"added {op.component.id}"
        case RemoveComponent():
            return f"removed {op.component}"
        case SetParam():
            return f"set {op.component} {op.param} to {op.value}"
        case ReconnectPin():
            return f"moved {op.component} pin {op.pin} to node {op.node}"
    return str(op)


def _run_edits(state: _GraphState) -> list[EditRecord]:
    """The Quick Fix records added since this run's check."""
    return [e for e in state.get("edits", [])[state.get("edits_at_check", 0):] if e.author == "quickfix"]


def _template(outcome: str, records: list[EditRecord]) -> str:
    ops = [op for r in records if r.accepted for op in r.ops]
    if not ops:
        return outcome
    return f"{outcome} Changes: {'; '.join(_describe(op) for op in ops)}."


def _summary(state: _GraphState, outcome: str, records: list[EditRecord]) -> str:
    def issues(items: list[Issue]) -> str:
        return "; ".join(f"{i.code}: {i.message}" for i in items) or "none"

    edits = [f"{'accepted' if r.accepted else 'rejected'}: {', '.join(_describe(op) for op in r.ops)}"
             f" (reason: {r.reason})" for r in records]
    return "\n".join([f"Outcome: {outcome}", f"Edits: {' | '.join(edits) or 'none'}",
                      f"Issues before: {issues(state.get('initial_issues', []))}",
                      f"Issues after: {issues(state.get('issues', []))}"])


def _explain_prompt() -> str:
    return resources.files("circuit_sketcher.agents").joinpath("prompts/explain.md").read_text(encoding="utf-8")


def _explain_node(model: BaseChatModel | None) -> Callable[[_GraphState], dict]:
    def explain(state: _GraphState) -> dict:
        outcome = state.get("outcome") or (FIXED if state.get("verdict") == "pass" else NOTHING)
        records = _run_edits(state)
        text = _template(outcome, records)
        if model is not None:
            try:
                # nostream: the model's raw text never reaches the token stream, only the message
                # below does, so what streams is what is stored, outcome first.
                reply = model.invoke([SystemMessage(_explain_prompt()),
                                      HumanMessage(_summary(state, outcome, records))],
                                     config={"tags": [TAG_NOSTREAM]})
                text = _with_outcome(outcome, reply.text) if reply.text else text
            except Exception:  # the template stands in; the run's result does not depend on wording
                logger.warning("explain model failed, using the template", exc_info=True)
        return {"outcome": outcome, "messages": [AIMessage(text)]}
    return explain


def _with_outcome(outcome: str, reply: str) -> str:
    """The model's text after the outcome sentence, so it can never claim a result the run did not have."""
    reply = reply.strip()
    return reply if reply.startswith(outcome) else f"{outcome} {reply}"


def build_lab_graph(*, quickfix, explain_model: BaseChatModel | None, sim: Sim,
                    checkpointer) -> CompiledStateGraph:
    graph = StateGraph(_GraphState, input_schema=LabInput, output_schema=LabOutput)
    graph.add_node("ingest", _ingest)
    graph.add_node("snapshot_user_edits", _snapshot_user_edits)
    graph.add_node("check", _check_node(sim))
    graph.add_node("quickfix", _quickfix_node(quickfix, sim))
    graph.add_node("approve", _approve)
    graph.add_node("apply_edits", _apply_edits)
    graph.add_node("verify", _verify_node(sim))
    graph.add_node("explain", _explain_node(explain_model))
    graph.add_edge(START, "ingest")
    graph.add_conditional_edges("ingest", _route_after_ingest, ["snapshot_user_edits", END])
    graph.add_edge("snapshot_user_edits", "check")
    graph.add_conditional_edges("check", _route, ["quickfix", "explain"])
    graph.add_conditional_edges("quickfix", _route_after_quickfix, ["approve", "explain"])
    graph.add_conditional_edges("verify", _route_after_verify, ["quickfix", "explain"])
    graph.add_edge("explain", END)
    return graph.compile(checkpointer=checkpointer)


def _ngspice_op(c: Circuit) -> SimResult:
    return simulate(c, [Op()])


@functools.cache
def dev_graph() -> CompiledStateGraph:
    """The lab graph on the env models with no checkpointer, as a graph factory for langgraph.json.

    A factory, not a module-level graph: the langgraph loader reads module attributes straight from
    the module dict (a module `__getattr__` is not consulted), and a graph built at import time would
    make importing this module need the model env vars. Studio supplies the checkpointer.
    """
    return build_lab_graph(quickfix=build_quickfix(primary_model(), fallback_model()),
                           explain_model=primary_model(), sim=_ngspice_op, checkpointer=None)
