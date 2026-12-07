"""Record a real Quick Fix run on a gallery circuit as replays/<gallery_id>.json.

Reads the model settings (QUICKFIX_MODEL, FALLBACK_MODEL and their keys) from .env or the environment, and
needs the sim worker up. Run from the repo root: uv run python -m scripts.record_replay led_no_resistor

The run is real: real models, real sim worker, the same graph the live API runs. Each approval is
answered with "approve" and recorded as a `decision` event. The file is written only when the run
ends with `done` and the fixed outcome. The file holds the SSE events and a model name, nothing else.
"""
import argparse
import json
import os
import re
import sys
import time
import uuid
from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from circuit_sketcher.api.replays import REPLAYS_DIR
from circuit_sketcher.api.sse import graph_events
from circuit_sketcher.graph.graph import FIXED, build_lab_graph, lab_serde
from evals.env import load_env

GALLERY_DIR = Path(__file__).resolve().parent.parent / "web" / "src" / "gallery"
APPROVE = {"type": "approve"}
MAX_APPROVALS = 5  # a run asks once per round; this only stops a loop that never ends
_ID = re.compile(r"^[a-z0-9_]+$")
# What a replay must never hold: this project's key shapes (Gemini, Groq, LangSmith, generic sk-) and local
# paths (Windows drive, common Unix roots). Matched against the serialized JSON. One source of truth: the
# recorder checks it before writing and the test checks it on every committed file.
LEAK_PATTERN = re.compile(
    r"AIza[0-9A-Za-z_-]{30,}|gsk_[A-Za-z0-9]{20,}|lsv2_[A-Za-z0-9_]{20,}|\bsk-[A-Za-z0-9_-]{16,}"
    r"|(?<!\w)[A-Za-z]:[\\/]|(?<![\w.:/])/(?:home|Users|tmp|var|srv|opt)/[\w.-]+")


class NotRecordable(Exception):
    """The run did not end `done` with the fixed outcome, so there is nothing worth replaying."""


def events_from_chunks(chunks: Iterable[tuple[float, bytes]], start: float) -> list[dict]:
    """SSE byte chunks with the time each arrived (seconds) as `{t_ms, event, data}`, times relative to `start`."""
    events = []
    for arrived, chunk in chunks:
        fields = dict(line.split(": ", 1) for line in chunk.decode().strip().split("\n"))
        events.append({"t_ms": round((arrived - start) * 1000), "event": fields["event"],
                       "data": json.loads(fields["data"])})
    return events


def with_decisions(events: list[dict]) -> list[dict]:
    """`events` with one `decision` (approve) right after each `approval`, so the replay shows what the user chose."""
    out = []
    for event in events:
        out.append(event)
        if event["event"] == "approval":
            out.append({"t_ms": event["t_ms"], "event": "decision", "data": dict(APPROVE)})
    return out


def require_fixed(events: list[dict]) -> None:
    last = events[-1] if events else None
    if last is None or last["event"] != "done" or last["data"].get("outcome") != FIXED:
        shown = "no events" if last is None else f"{last['event']} {json.dumps(last['data'])[:200]}"
        raise NotRecordable(f"The run did not end fixed ({shown}). Nothing was written.")


def require_clean(replay: dict) -> None:
    """Raise NotRecordable when the serialized replay looks like it holds a key or a local path. Never echoes the match."""
    if LEAK_PATTERN.search(json.dumps(replay)):
        raise NotRecordable("The replay holds something that looks like a key or a local path. Nothing was written.")


def record(lab, xml: str, *, gallery_id: str, model: str, today: str | None = None,
           clock: Callable[[], float] = time.monotonic) -> dict:
    """Run `xml` through `lab`, approving every interrupt on the same thread. Raises NotRecordable."""
    start = clock()
    config = {"configurable": {"thread_id": uuid.uuid4().hex}}
    graph_input: object = {"circuitjs": xml, "request": "fix"}
    events: list[dict] = []
    for _ in range(MAX_APPROVALS + 1):
        stream = ((clock(), chunk) for chunk in graph_events(lab, graph_input, config))
        segment = events_from_chunks(stream, start)
        events += with_decisions(segment)
        if not segment or segment[-1]["event"] != "approval":
            break
        graph_input = Command(resume=dict(APPROVE))
    require_fixed(events)
    replay = {"gallery_id": gallery_id, "recorded_at": today or date.today().isoformat(), "model": model,
              "events": events}
    require_clean(replay)
    return replay


def _live_lab():
    from circuit_sketcher.agents.models import fallback_model, primary_model
    from circuit_sketcher.agents.quickfix import build_quickfix
    from circuit_sketcher.check import _default_sim

    return build_lab_graph(quickfix=build_quickfix(primary_model(), fallback_model()),
                           explain_model=primary_model(), sim=_default_sim,
                           checkpointer=InMemorySaver(serde=lab_serde()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("gallery_id", help="a file name in web/src/gallery/ without .xml")
    gallery_id = parser.parse_args(argv).gallery_id
    load_env()
    source = GALLERY_DIR / f"{gallery_id}.xml"
    if not _ID.match(gallery_id) or not source.is_file():
        print(f"No gallery circuit named {gallery_id!r} in {GALLERY_DIR.name}.", file=sys.stderr)
        return 2
    try:
        replay = record(_live_lab(), source.read_text(encoding="utf-8"), gallery_id=gallery_id,
                        model=os.environ.get("QUICKFIX_MODEL", "unknown"))
    except NotRecordable as err:
        print(err, file=sys.stderr)
        return 1
    REPLAYS_DIR.mkdir(exist_ok=True)
    target = REPLAYS_DIR / f"{gallery_id}.json"
    target.write_text(json.dumps(replay, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {target.name}: {len(replay['events'])} events. Read it before you commit it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
