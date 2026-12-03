"""Typed edit operations. The agent proposes these; it never rewrites a whole circuit."""
from typing import Annotated, Literal, Sequence, Union

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from .schema import Circuit, Component, Id, Node


class _Op(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AddComponent(_Op):
    op: Literal["add_component"] = "add_component"
    component: Component


class RemoveComponent(_Op):
    op: Literal["remove_component"] = "remove_component"
    component: Id


class SetParam(_Op):
    op: Literal["set_param"] = "set_param"
    component: Id
    param: str
    # Left to right with StrictBool first, so True stays True instead of becoming 1.0.
    value: StrictBool | float | str = Field(union_mode="left_to_right")


class ReconnectPin(_Op):
    op: Literal["reconnect_pin"] = "reconnect_pin"
    component: Id
    pin: str
    node: Node


EditOp = Annotated[Union[AddComponent, RemoveComponent, SetParam, ReconnectPin], Field(discriminator="op")]


class EditError(Exception):
    def __init__(self, op_index: int, reason: str):
        super().__init__(f"edit {op_index}: {reason}")
        self.op_index = op_index
        self.reason = reason


def _apply_one(c: Circuit, op: EditOp) -> Circuit:
    d = c.model_dump()
    comps = list(d["components"])
    d["components"] = comps

    def find(component_id: str) -> dict:
        for x in comps:
            if x["id"] == component_id:
                return x
        raise LookupError(f"no component {component_id} in the circuit")

    match op:
        case AddComponent():
            comps.append(op.component.model_dump())
        case RemoveComponent():
            comps.remove(find(op.component))
            d["layout"].pop(op.component, None)
        case SetParam():
            find(op.component)["params"][op.param] = op.value
        case ReconnectPin():
            target = find(op.component)
            if op.pin not in target["pins"]:
                raise LookupError(f"{op.component} has no pin {op.pin}")
            target["pins"][op.pin] = op.node
    return Circuit.model_validate(d)


def apply_edits(c: Circuit, ops: Sequence[EditOp]) -> Circuit:
    """Return a new validated circuit. Never mutates `c`. Raises EditError naming the failing op."""
    current = c
    for i, op in enumerate(ops):
        try:
            current = _apply_one(current, op)
        except (ValidationError, LookupError) as err:
            raise EditError(i, str(err)) from err
    return current
