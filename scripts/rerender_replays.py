"""Re-render the `canvas_update` XML of every recorded replay with the current exporter, offline.

The recorded run is not touched: events, timings, text and decisions stay as they were. Each
`canvas_update` is recomputed from the ops the recording itself approved, applied in order to the
gallery circuit the run started from. No model is called and no simulator is needed.
Run from the repo root: uv run python -m scripts.rerender_replays
"""
import copy
import json
import sys
from collections.abc import Iterator

from pydantic import TypeAdapter

from circuit_sketcher.api.replays import REPLAYS_DIR
from circuit_sketcher.circuit.edits import EditOp, apply_edits
from circuit_sketcher.circuit.schema import Circuit
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from circuit_sketcher.graph.state import Approve, Decision, EditDecision, Proposal, Reject
from scripts.record_replay import GALLERY_DIR, NotRecordable, require_clean, require_fixed

_DECISION = TypeAdapter(Decision)


def _approved_batches(replay: dict) -> Iterator[tuple[int, list[EditOp]]]:
    """`(event index, ops)` for each `canvas_update`: the ops the run's decision approved just before it.

    Raises ValueError for a canvas_update with no decision before it.
    """
    proposed: Proposal | None = None
    pending: list[EditOp] | None = None
    for index, event in enumerate(replay["events"]):
        if event["event"] == "approval":
            proposed, pending = Proposal.model_validate(event["data"]["proposal"]), None
        elif event["event"] == "decision":
            decision = _DECISION.validate_python(event["data"])
            if isinstance(decision, Approve) and proposed is not None:
                pending = list(proposed.ops)
            elif isinstance(decision, EditDecision):
                pending = list(decision.ops)
            elif isinstance(decision, Reject):
                pending = []
            else:
                raise ValueError(f"event {index}: a decision with no proposal before it")
        elif event["event"] == "canvas_update":
            if pending is None:
                raise ValueError(f"event {index}: a canvas_update with no decision before it")
            yield index, pending
            pending = None


def canvas_ops(replay: dict) -> Iterator[tuple[int, list[EditOp]]]:
    """`(event index, ops)` for each `canvas_update`: every op approved so far, in order.

    Applied to the gallery circuit the run started from, these give that canvas_update's circuit, which
    is what POST /api/preview does for the same ops.
    """
    so_far: list[EditOp] = []
    for index, batch in _approved_batches(replay):
        so_far = [*so_far, *batch]
        yield index, so_far


def canvas_circuits(replay: dict, gallery_xml: str) -> Iterator[tuple[int, Circuit]]:
    """`(event index, circuit)` for each `canvas_update`: the circuit the run's approved ops produce.

    Raises ValueError for a canvas_update with no decision before it, and EditError when an op does
    not apply (the recording and the code disagree).
    """
    current = import_circuitjs(gallery_xml).circuit
    for index, batch in _approved_batches(replay):
        current = apply_edits(current, batch)
        yield index, current


def rerender(replay: dict, gallery_xml: str) -> dict:
    """A copy of `replay` whose `canvas_update` XML is exported from the recorded approved ops."""
    out = copy.deepcopy(replay)
    for index, circuit in canvas_circuits(replay, gallery_xml):
        out["events"][index]["data"]["circuitjs"] = export_circuitjs(circuit)
    return out


def main() -> int:
    rendered = {}
    for path in sorted(REPLAYS_DIR.glob("*.json")):
        replay = json.loads(path.read_text(encoding="utf-8"))
        source = GALLERY_DIR / f"{replay['gallery_id']}.xml"
        new = rerender(replay, source.read_text(encoding="utf-8"))
        try:
            require_clean(new)
            require_fixed(new["events"])
        except NotRecordable as err:
            print(f"{path.name}: {err}", file=sys.stderr)
            return 1
        rendered[path] = new
    for path, replay in rendered.items():
        path.write_text(json.dumps(replay, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Re-rendered {path.name}. Read the diff before you commit it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
