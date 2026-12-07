"""Lab graph state, edit records and user decisions for Plan 3."""
import operator
from typing import Annotated, Literal, TypedDict, Union

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

from circuit_sketcher.circuit.edits import EditOp
from circuit_sketcher.circuit.schema import Circuit, Issue

Verdict = Literal["pass", "fail", "unverified"]


class Proposal(BaseModel):
    ops: list[EditOp] = Field(min_length=1, max_length=6)
    reason: str = Field(max_length=400)


class EditRecord(BaseModel):
    id: str
    ops: list[EditOp]
    author: Literal["user", "quickfix"]
    reason: str
    sim_id: str | None
    accepted: bool
    ts: float
    # Full snapshot, only for author="user" (C9).
    circuit: Circuit | None = None


class SimSummary(BaseModel):
    ok: bool
    error: str | None
    issue_codes: list[str]


class Approve(BaseModel):
    type: Literal["approve"] = "approve"


class Reject(BaseModel):
    type: Literal["reject"] = "reject"
    reason: str = ""


class EditDecision(BaseModel):
    type: Literal["edit"] = "edit"
    ops: list[EditOp]


Decision = Annotated[Union[Approve, Reject, EditDecision], Field(discriminator="type")]


def merge_dicts(a: dict, b: dict) -> dict:
    return {**a, **b}


class LabState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    circuit: Circuit
    edits: Annotated[list[EditRecord], operator.add]
    issues: list[Issue]
    sims: Annotated[dict[str, SimSummary], merge_dicts]
    proposal: Proposal | None
    verdict: Verdict | None
    rounds: int
    outcome: str | None


class LabInput(TypedDict):
    circuitjs: str
    request: Literal["fix"]


class LabOutput(TypedDict):
    circuit: Circuit
    issues: list[Issue]
    edits: list[EditRecord]
    outcome: str | None
