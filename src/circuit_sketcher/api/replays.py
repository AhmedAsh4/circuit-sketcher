"""GET /api/replays/{gallery_id}: a recorded real run streamed back as SSE. Anonymous, no LIVE_RUNS.

The replay files are read once at startup into a dict. The id from the URL is only ever a dict key,
never part of a path.
"""
import asyncio
import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .sse import sse

logger = logging.getLogger(__name__)

REPLAYS_DIR = Path(__file__).resolve().parents[3] / "replays"
LABEL = "Replay of a real run"
NOT_FOUND = "No such replay."
MAX_GAP_S = 0.4

router = APIRouter()


def _valid(replay: object, stem: str) -> bool:
    if not isinstance(replay, dict) or replay.get("gallery_id") != stem:
        return False
    if not all(isinstance(replay.get(k), str) for k in ("recorded_at", "model")):
        return False
    events = replay.get("events")
    return isinstance(events, list) and all(
        isinstance(e, dict) and isinstance(e.get("t_ms"), int) and isinstance(e.get("event"), str)
        and isinstance(e.get("data"), dict) for e in events)


def load_replays(directory: Path = REPLAYS_DIR) -> dict[str, dict]:
    """Every well-formed `<gallery_id>.json` in `directory`, keyed by gallery_id. Bad files are logged and skipped."""
    replays: dict[str, dict] = {}
    for path in sorted(directory.glob("*.json")):
        try:
            replay = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            logger.exception("could not read replay file %s", path.name)
            continue
        if _valid(replay, path.stem):
            replays[path.stem] = replay
        else:
            logger.error("replay file %s is malformed or its gallery_id differs from its name", path.name)
    return replays


async def _stream(replay: dict) -> AsyncIterator[bytes]:
    yield sse("replay", {"label": LABEL, "recorded_at": replay["recorded_at"], "model": replay["model"]})
    previous = 0
    for event in replay["events"]:
        await asyncio.sleep(min(max(event["t_ms"] - previous, 0) / 1000, MAX_GAP_S))
        previous = event["t_ms"]
        yield sse(event["event"], event["data"])


@router.get("/api/replays/{gallery_id}", response_model=None)
async def get_replay(request: Request, gallery_id: str) -> StreamingResponse | JSONResponse:
    from .app import TOO_MANY, _error  # app.py includes this router, so import late

    if not request.app.state.limiter.allow(request.client.host if request.client else "unknown"):
        return _error(429, TOO_MANY)
    replay = request.app.state.replays.get(gallery_id)
    if replay is None:
        raise HTTPException(404, NOT_FOUND)
    return StreamingResponse(_stream(replay), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store"})
