"""Live lab runs over SSE: per-user threads, active-run leases, daily quotas, and kill switch."""
import hashlib
import json
import logging
import os
import queue
import re
import threading
import uuid
from collections.abc import Callable, Iterator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from langgraph.types import Command
from pydantic import TypeAdapter, ValidationError

from ..circuit.edits import EditError, apply_edits
from ..graph.state import Decision, EditDecision
from .session import FORBIDDEN, limits, live_runs, require_csrf, require_session, utc_today
from .sse import OOPS, graph_events
from .store import AuthStore, Session

logger = logging.getLogger(__name__)

PAUSED = "This thread is waiting for your approval."
NOT_PAUSED = "This thread is not waiting for an approval."
BUSY = "This thread is already running. Wait for it to finish."
UNAVAILABLE = "Live runs are not available right now."
NOT_FOUND = "No such thread."
USER_LIMIT = "You have used all {limit} live fixes for today. Quota resets at 00:00 UTC."
GLOBAL_LIMIT = "Daily live-fix capacity has been reached for today. Try again after 00:00 UTC, or watch a replay."
BAD_DECISION = ('The request body must be JSON like {"type": "approve"}, {"type": "reject"} '
                'or {"type": "edit", "ops": [...]}.')
BAD_RUN = 'The request body must be JSON like {"circuitjs": "<cir ...>", "request": "fix"}.'
EDIT_COUNT = "An edit must have between 1 and {max} changes."
MAX_EDIT_OPS = 6
LEASE_TTL_S = 300
_THREAD_ID = re.compile(r"^[0-9a-f]{32}$")
_DECISION = TypeAdapter(Decision)
_DONE = object()


def _require_live() -> None:
    if not live_runs():
        raise HTTPException(403, FORBIDDEN)


def _owned_thread(request: Request, thread_id: str, session: Session = Depends(require_session)) -> str:
    if not _THREAD_ID.match(thread_id) or not request.app.state.auth_store.owns_thread(thread_id, session.user.id):
        raise HTTPException(404, NOT_FOUND)
    return thread_id


def _lab(request: Request):
    lab = getattr(request.app.state, "lab", None)
    if lab is None:
        raise HTTPException(503, UNAVAILABLE)
    return lab


router = APIRouter(prefix="/api/threads", dependencies=[Depends(_require_live), Depends(require_session)])


def _run_config(thread_id: str, user_id: UUID | None = None) -> dict:
    run_id = uuid.uuid4()
    metadata: dict[str, Any] = {
        "thread_id": thread_id,
        "arm": "quickfix",
        "model": os.environ.get("QUICKFIX_MODEL", ""),
    }
    if user_id is not None:
        metadata["user_id"] = hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()[:16]
    # root_run_id repeats run_id: graph nodes cannot read run_id, and verify files its feedback on it.
    return {
        "configurable": {"thread_id": thread_id, "root_run_id": str(run_id)},
        "metadata": metadata,
        "run_name": "lab",
        "run_id": run_id,
    }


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


def _admit(
    lab,
    store: AuthStore,
    thread_id: str,
    owner_id: UUID,
    *,
    want_paused: bool,
    decision=None,
    charge: bool,
) -> tuple[str | None, JSONResponse | None]:
    """Acquire the Postgres lease, check graph pause/edit validity, and reserve daily quota on /runs.

    Runs off the event loop. Any refusal or error releases the lease before returning.
    """
    run_id = uuid.uuid4().hex
    if not store.acquire_lease(thread_id, owner_id, run_id, ttl_s=LEASE_TTL_S):
        return None, JSONResponse({"detail": BUSY}, status_code=409)
    try:
        refusal = _refusal(lab, thread_id, want_paused, decision)
    except Exception:
        logger.exception("could not read the state of thread %s", thread_id)
        refusal = JSONResponse({"detail": OOPS}, status_code=500)
    if refusal is not None:
        store.release_lease(thread_id, run_id)
        return None, refusal
    if charge:
        user_limit, global_limit = limits()
        try:
            verdict = store.reserve_run(owner_id, utc_today(), user_limit, global_limit)
        except Exception:
            logger.exception("could not reserve daily quota for thread %s", thread_id)
            store.release_lease(thread_id, run_id)
            return None, JSONResponse({"detail": OOPS}, status_code=500)
        if verdict != "ok":
            store.release_lease(thread_id, run_id)
            detail = USER_LIMIT.format(limit=user_limit) if verdict == "user" else GLOBAL_LIMIT
            return None, JSONResponse({"detail": detail}, status_code=429)
    return run_id, None


def _drain(lab, graph_input: Any, config: dict, release: Callable[[], None], out: queue.Queue) -> None:
    """Run the graph to its end, whether or not anyone still reads `out`."""
    try:
        for event in graph_events(lab, graph_input, config):
            out.put(event)
    finally:
        try:
            release()
        except Exception:
            logger.exception("failed to release lease for thread %s", config["configurable"]["thread_id"])
        out.put(_DONE)


def _stream(lab, graph_input: Any, thread_id: str, user_id: UUID, release: Callable[[], None]) -> StreamingResponse:
    """Start the run in a worker thread (which releases the lease) and stream what it yields."""
    out: queue.Queue = queue.Queue()  # unbounded, so the worker never blocks on a gone client
    threading.Thread(
        target=_drain,
        args=(lab, graph_input, _run_config(thread_id, user_id), release, out),
        daemon=True,
        name=f"lab-{thread_id}",
    ).start()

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


@router.post("", dependencies=[Depends(require_csrf)])
def new_thread(request: Request, session: Session = Depends(require_session)) -> JSONResponse:
    from .app import TOO_MANY

    if not request.app.state.limiter.allow(request.client.host if request.client else "unknown"):
        return JSONResponse({"detail": TOO_MANY}, status_code=429)
    tid = uuid.uuid4().hex
    request.app.state.auth_store.create_thread(tid, session.user.id)
    return JSONResponse({"thread_id": tid}, headers={"Cache-Control": "no-store"})


@router.post("/{thread_id}/runs", response_model=None, dependencies=[Depends(require_csrf)])
async def start_run(
    request: Request,
    thread_id: str = Depends(_owned_thread),
    lab=Depends(_lab),
    session: Session = Depends(require_session),
) -> StreamingResponse | JSONResponse:
    payload, too_big = await _json_body(request)
    if too_big is not None:
        return too_big
    graph_input = _run_input(payload)
    if graph_input is None:
        return JSONResponse({"detail": BAD_RUN}, status_code=422)
    store: AuthStore = request.app.state.auth_store
    run_id, refusal = await run_in_threadpool(
        _admit, lab, store, thread_id, session.user.id, want_paused=False, charge=True
    )
    if refusal is not None:
        return refusal
    assert run_id is not None
    return _stream(lab, graph_input, thread_id, session.user.id, lambda: store.release_lease(thread_id, run_id))


@router.post("/{thread_id}/resume", response_model=None, dependencies=[Depends(require_csrf)])
async def resume(
    request: Request,
    thread_id: str = Depends(_owned_thread),
    lab=Depends(_lab),
    session: Session = Depends(require_session),
) -> StreamingResponse | JSONResponse:
    payload, too_big = await _json_body(request)
    if too_big is not None:
        return too_big
    try:
        decision = _DECISION.validate_python(payload)
    except ValidationError:
        return JSONResponse({"detail": BAD_DECISION}, status_code=422)
    store: AuthStore = request.app.state.auth_store
    run_id, refusal = await run_in_threadpool(
        _admit, lab, store, thread_id, session.user.id, want_paused=True, decision=decision, charge=False
    )
    if refusal is not None:
        return refusal
    assert run_id is not None
    # A plain dict: the checkpoint stores it, and the approve node validates it again.
    return _stream(
        lab,
        Command(resume=decision.model_dump(mode="json")),
        thread_id,
        session.user.id,
        lambda: store.release_lease(thread_id, run_id),
    )


@router.get("/{thread_id}")
def get_thread(  # plain def: FastAPI runs it in the threadpool, so get_state stays off the loop
    thread_id: str = Depends(_owned_thread), lab=Depends(_lab)
) -> JSONResponse:
    state = lab.get_state({"configurable": {"thread_id": thread_id}})
    if not state.values:
        raise HTTPException(404, NOT_FOUND)
    circuit = state.values.get("circuit")
    return JSONResponse(
        {
            "paused": bool(state.interrupts),
            "circuit": None if circuit is None else circuit.model_dump(mode="json"),
            "issues": [i.model_dump(mode="json") for i in state.values.get("issues", [])],
            "edits": [e.model_dump(mode="json") for e in state.values.get("edits", [])],
        },
        headers={"Cache-Control": "no-store"},
    )
