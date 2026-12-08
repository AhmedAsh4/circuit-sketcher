"""HTTP API: POST /api/check, POST /api/preview, GET /api/health, auth, live run routes, and replays."""
import contextlib
import json
import os
from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from pydantic import Field, TypeAdapter

from ..agents.models import fallback_model, primary_model
from ..agents.quickfix import build_quickfix
from ..check import _default_sim, run_check
from ..circuit.edits import EditError, EditOp, apply_edits
from ..circuitjs.xml_export import export_circuitjs
from ..circuitjs.xml_import import MAX_BYTES, CircuitJSImportError, import_circuitjs
from ..graph.checkpoint import open_pool
from ..graph.graph import build_lab_graph, lab_serde
from .auth import load_oauth_config, router as auth_router
from .limits import RateLimiter
from .replays import load_replays, router as replays_router
from .runs import live_runs, router as runs_router
from .store import InMemoryAuthStore, PostgresAuthStore

SIM = _default_sim  # tests set this to None so they never reach the worker
TOO_MANY = "Too many checks at once. Wait a moment and try again."
MAX_PREVIEW_OPS = 6  # a Proposal holds at most six ops, so a preview never needs more
_OPS = TypeAdapter(Annotated[list[EditOp], Field(max_length=MAX_PREVIEW_OPS)])


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Validate OAuth config, and with LIVE_RUNS=1 open the shared pool/store and build the lab graph."""
    load_oauth_config(os.environ)
    if not live_runs():
        yield
        return
    quickfix = build_quickfix(primary_model(), fallback_model())
    explain = primary_model()
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if db_url:
        with open_pool(db_url) as pool:
            saver = PostgresSaver(pool, serde=lab_serde())
            app.state.auth_store = PostgresAuthStore(pool)
            app.state.lab = build_lab_graph(quickfix=quickfix, explain_model=explain, sim=SIM, checkpointer=saver)
            try:
                yield
            finally:
                app.state.lab = None
                app.state.auth_store = InMemoryAuthStore()
    else:
        saver = InMemorySaver(serde=lab_serde())
        app.state.auth_store = InMemoryAuthStore()
        app.state.lab = build_lab_graph(quickfix=quickfix, explain_model=explain, sim=SIM, checkpointer=saver)
        try:
            yield
        finally:
            app.state.lab = None
            app.state.auth_store = InMemoryAuthStore()


app = FastAPI(title="Circuit Sketcher", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)
app.state.limiter = RateLimiter()
app.state.auth_limiter = RateLimiter(rate=0.5, burst=10)
app.state.auth_store = InMemoryAuthStore()
app.state.oauth_http = httpx.Client(timeout=10.0, follow_redirects=False)
app.state.lab = None  # the lab graph; set by the lifespan, or by tests
app.state.replays = load_replays()  # recorded runs, read once; tests replace this


def _error(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status)


async def _read_body(request: Request) -> bytes | None:
    """The body, or None when it is over MAX_BYTES by its header or by the bytes sent."""
    try:
        if int(request.headers.get("content-length", "0")) > MAX_BYTES:
            return None
    except ValueError:
        return None
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BYTES:
            return None
    return bytes(body)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


async def _admit(request: Request) -> bytes | JSONResponse:
    """The request body, or the 429 or 413 answer when the rate limit or the size cap stops it."""
    if not app.state.limiter.allow(request.client.host if request.client else "unknown"):
        return _error(429, TOO_MANY)
    body = await _read_body(request)
    if body is None:
        return _error(413, f"The circuit is too large (over {MAX_BYTES} bytes).")
    return body


@app.post("/api/check")
async def check(request: Request) -> JSONResponse:
    body = await _admit(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        xml = json.loads(body)["circuitjs"]
    except (ValueError, TypeError, KeyError):
        xml = None
    if not isinstance(xml, str):
        return _error(422, 'The request body must be JSON like {"circuitjs": "<cir ...>"}.')
    try:
        result = await run_in_threadpool(run_check, xml, SIM)
    except CircuitJSImportError as err:
        return _error(422, str(err))
    return JSONResponse({
        "circuit": result.circuit.model_dump(mode="json"),
        "issues": [i.model_dump(mode="json") for i in result.issues],
        "sim": {"ok": result.sim_ok, "error": result.sim_error},
        "measurements": [m.model_dump(mode="json") for m in result.measurements],
    })


def _preview(xml: str, ops: list[EditOp]) -> str:
    """The drawing of `xml` after `ops`, as CircuitJS XML. Raises CircuitJSImportError, EditError, ValueError."""
    return export_circuitjs(apply_edits(import_circuitjs(xml).circuit, ops))


@app.post("/api/preview")
async def preview(request: Request) -> JSONResponse:
    """The drawing a proposal's ops would produce. Reads and edits the posted circuit only: no sim, no model."""
    body = await _admit(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        data = json.loads(body)
        xml, ops = data["circuitjs"], _OPS.validate_python(data["ops"])
    except (ValueError, TypeError, KeyError):  # a pydantic ValidationError is a ValueError
        xml = None
    if not isinstance(xml, str):
        return _error(422, f'The request body must be JSON like {{"circuitjs": "<cir ...>", "ops": [...]}}, '
                           f"with at most {MAX_PREVIEW_OPS} edit operations.")
    try:
        drawn = await run_in_threadpool(_preview, xml, ops)
    except CircuitJSImportError as err:
        return _error(400, str(err))
    except EditError as err:
        return _error(422, err.reason)
    except ValueError as err:  # the edited circuit cannot be drawn
        return _error(422, str(err))
    return JSONResponse({"circuitjs": drawn})


app.include_router(auth_router)
app.include_router(runs_router)
app.include_router(replays_router)
