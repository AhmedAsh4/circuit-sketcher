"""check_edits: try edit ops on a copy of the drawn circuit and report what the checker finds."""
import json
from collections.abc import Callable
from dataclasses import dataclass

from langchain.tools import ToolRuntime, tool
from pydantic import TypeAdapter, ValidationError

from ..check import check_circuit
from ..circuit.edits import EditError, EditOp, apply_edits
from ..circuit.schema import Circuit

_OP = TypeAdapter(EditOp)


@dataclass(frozen=True)
class LabContext:
    circuit: Circuit
    sim: Callable | None


def _json(payload: dict) -> str:
    return json.dumps(payload, separators=(",", ":"))


def _op_error(err: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in err.errors()[:3])


def _parse_ops(ops: list) -> tuple[list[EditOp], dict | None]:
    parsed = []
    for i, raw in enumerate(ops):
        try:
            parsed.append(_OP.validate_python(raw))
        except ValidationError as err:
            return [], {"error": _op_error(err), "op_index": i}
    return parsed, None


def _invalid_args(err: ValidationError) -> str:
    """A malformed op fails tool-arg validation; report it like an apply error instead of raising."""
    loc = err.errors()[0]["loc"]
    index = loc[1] if len(loc) > 1 and loc[0] == "ops" and isinstance(loc[1], int) else 0
    return _json({"error": _op_error(err), "op_index": index})


@tool
def check_edits(ops: list[EditOp], runtime: ToolRuntime[LabContext]) -> str:
    """Try edit ops on a copy of the drawn circuit and return the issues the checker finds.

    Nothing is saved. Returns JSON with `issues` (code, components, message) and `sim_ok`,
    or `error` and `op_index` when an op cannot be applied.
    """
    parsed, failure = _parse_ops(ops)
    if failure:
        return _json(failure)
    ctx = runtime.context
    try:
        edited = apply_edits(ctx.circuit, parsed)
    except EditError as err:
        return _json({"error": err.reason, "op_index": err.op_index})
    result = check_circuit(edited, sim=ctx.sim)
    issues = [{"code": i.code, "components": list(i.components), "message": i.message} for i in result.issues]
    return _json({"issues": issues, "sim_ok": result.sim_ok})


# A typed `ops` schema is what lets Gemini fill op fields (an anyOf with `dict` made it send `{}`).
check_edits.handle_validation_error = _invalid_args
