"""Live lab runs over SSE: start a thread, run it, resume it after approval, read its state.

Every /api/threads* route is off (403) unless LIVE_RUNS=1, read per request.
"""
import json
import logging
import os
import queue
import re
import threading
import uuid
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from langgraph.types import Command
from pydantic import TypeAdapter, ValidationError

from ..circuit.edits import EditError, apply_edits
from ..graph.state import Decision, EditDecision
from .sse import OOPS, graph_events

logger = logging.getLogger(__name__)

FORBIDDEN = "Live runs need sign-in, which is coming soon. Watch a replay of a real run instead."
PAUSED = "This thread is waiting for your approval."
NOT_PAUSED = "This thread is not waiting for an approval."
BUSY = "This thread is already running. Wait for it to finish."
UNAVAILABLE = "Live runs are not available right now."
NOT_FOUND = "No such thread."
BAD_DECISION = ('The request body must be JSON like {"type": "approve"}, {"type": "reject"} '
                'or {"type": "edit", "ops": [...]}.')
BAD_RUN = 'The request body must be JSON like {"circuitjs": "<cir ...>", "request": "fix"}.'
EDIT_COUNT = "An edit must have between 1 and {max} changes."
MAX_EDIT_OPS = 6
_THREAD_ID = re.compile(r"^[0-9a-f]{32}$")
_DECISION = TypeAdapter(Decision)
_DONE = object()

# ponytail: in-process locks, one per thread, never evicted. Plan 4 brings the real lock.
_LOCKS: dict[str, threading.Lock] = {}


def live_runs() -> bool:
    return os.environ.get("LIVE_RUNS") == "1"


def _require_live() -> None:
    if not live_runs():
        raise HTTPException(403, FORBIDDEN)


def _thread_id(thread_id: str) -> str:
    if not _THREAD_ID.match(thread_id):
        raise HTTPException(404, NOT_FOUND)
    return thread_id


def _lab(request: Request):
    lab = getattr(request.app.state, "lab", None)
    if lab is None:
        raise HTTPException(503, UNAVAILABLE)
    return lab


config_router = APIRouter()
router = APIRouter(prefix="/api/threads", dependencies=[Depends(_require_live)])


@config_router.get("/api/config")
def get_config() -> dict:
    return {"live_runs": live_runs()}


def _run_config(thread_id: str) -> dict:
    run_id = uuid.uuid4()
    # root_run_id repeats run_id: graph nodes cannot read run_id, and verify files its feedback on it.
    return {"configurable": {"thread_id": thread_id, "root_run_id": str(run_id)},
            "metadata": {"thread_id": thread_id, "arm": "quickfix",
                         "model": os.environ.get("QUICKFIX_MODEL", "")},
            "run_name": "lab", "run_id": run_id}


def _paused(lab, thread_id: str) -> bool:
    return bool(lab.get_state({"configurable": {"thread_id": thread_id}}).interrupts)


def _decision_error(lab, thread_id: str, decision) -> str | None:
    """Why an edit decision cannot apply to the thread's circuit, or None when it can."""
    if not isinstance(decision, EditDecision):
        return None
    if not 1 <= len(decision.ops) <= MAX_EDIT_OPS:
        return EDIT_COUNT.format(max=MAX_EDIT_OPS)
    circuit = lab.get_state({"configurable": {"thread_id": thread_id}}).values["circuit"]
    try:
        apply_edits(circuit, decision.ops)
    except EditError as err:
        return err.reason
    return None


def _refusal(lab, thread_id: str, want_paused: bool, decision) -> JSONResponse | None:
    if _paused(lab, thread_id) != want_paused:
        return JSONResponse({"detail": NOT_PAUSED if want_paused else PAUSED}, status_code=409)
    if (reason := _decision_error(lab, thread_id, decision)) is not None:
        return JSONResponse({"detail": reason}, status_code=422)
    return None


def _admit(lab, thread_id: str, *, want_paused: bool,
           decision=None) -> "tuple[threading.Lock | None, JSONResponse | None]":
    """Take the thread's lock if the run may start. Blocking (reads state), so call it off the loop.

    On any refusal or error the lock is not held and the response says why.
    """
    lock = _LOCKS.setdefault(thread_id, threading.Lock())
    if not lock.acquire(blocking=False):
        return None, JSONResponse({"detail": BUSY}, status_code=409)
    try:
        refusal = _refusal(lab, thread_id, want_paused, decision)
    except Exception:
        logger.exception("could not read the state of thread %s", thread_id)
        refusal = JSONResponse({"detail": OOPS}, status_code=500)
    if refusal is not None:
        lock.release()
        return None, refusal
    return lock, None


def _drain(lab, graph_input: Any, config: dict, lock: threading.Lock, out: queue.Queue) -> None:
    """Run the graph to its end, whether or not anyone still reads `out`."""
    try:
        for event in graph_events(lab, graph_input, config):
            out.put(event)
    finally:
        lock.release()
        out.put(_DONE)


def _stream(lab, graph_input: Any, thread_id: str, lock: threading.Lock) -> StreamingResponse:
    """Start the run in a worker thread (which releases `lock`) and stream what it yields."""
    out: queue.Queue = queue.Queue()  # unbounded, so the worker never blocks on a gone client
    threading.Thread(target=_drain, args=(lab, graph_input, _run_config(thread_id), lock, out),
                     daemon=True, name=f"lab-{thread_id}").start()

    def read() -> Iterator[bytes]:
        while (event := out.get()) is not _DONE:
            yield event

    return StreamingResponse(read(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


async def _json_body(request: Request) -> tuple[Any, JSONResponse | None]:
    from .app import _error, _read_body  # app.py includes this router, so import late
    from ..circuitjs.xml_import import MAX_BYTES

    body = await _read_body(request)
    if body is None:
        return None, _error(413, f"The circuit is too large (over {MAX_BYTES} bytes).")
    try:
        return json.loads(body), None
    except (ValueError, RecursionError):  # a deeply nested body within MAX_BYTES is bad input, not a 500
        return None, None


def _run_input(payload: Any) -> dict | None:
    if not isinstance(payload, dict) or not isinstance(payload.get("circuitjs"), str):
        return None
    if payload.get("request", "fix") != "fix":
        return None
    return {"circuitjs": payload["circuitjs"], "request": "fix"}


@router.post("")
def new_thread() -> dict:
    return {"thread_id": uuid.uuid4().hex}


@router.post("/{thread_id}/runs", response_model=None)
async def start_run(request: Request, thread_id: str = Depends(_thread_id),
                    lab=Depends(_lab)) -> StreamingResponse | JSONResponse:
    payload, too_big = await _json_body(request)
    if too_big is not None:
        return too_big
    graph_input = _run_input(payload)
    if graph_input is None:
        return JSONResponse({"detail": BAD_RUN}, status_code=422)
    lock, refusal = await run_in_threadpool(_admit, lab, thread_id, want_paused=False)
    if refusal is not None:
        return refusal
    return _stream(lab, graph_input, thread_id, lock)


@router.post("/{thread_id}/resume", response_model=None)
async def resume(request: Request, thread_id: str = Depends(_thread_id),
                 lab=Depends(_lab)) -> StreamingResponse | JSONResponse:
    payload, too_big = await _json_body(request)
    if too_big is not None:
        return too_big
    try:
        decision = _DECISION.validate_python(payload)
    except ValidationError:
        return JSONResponse({"detail": BAD_DECISION}, status_code=422)
    lock, refusal = await run_in_threadpool(_admit, lab, thread_id, want_paused=True, decision=decision)
    if refusal is not None:
        return refusal
    # A plain dict: the checkpoint stores it, and the approve node validates it again.
    return _stream(lab, Command(resume=decision.model_dump(mode="json")), thread_id, lock)


@router.get("/{thread_id}")
def get_thread(  # plain def: FastAPI runs it in the threadpool, so get_state stays off the loop
        thread_id: str = Depends(_thread_id), lab=Depends(_lab)) -> dict:
    state = lab.get_state({"configurable": {"thread_id": thread_id}})
    if not state.values:
        raise HTTPException(404, NOT_FOUND)
    circuit = state.values.get("circuit")
    return {"paused": bool(state.interrupts),
            "circuit": None if circuit is None else circuit.model_dump(mode="json"),
            "issues": [i.model_dump(mode="json") for i in state.values.get("issues", [])],
            "edits": [e.model_dump(mode="json") for e in state.values.get("edits", [])]}
