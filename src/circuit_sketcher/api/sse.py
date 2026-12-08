"""Server-sent events for lab runs: one `event:` and one `data:` line per event."""
import json
import logging
from collections.abc import Iterator
from typing import Any

from langchain_core.messages import AIMessageChunk

logger = logging.getLogger(__name__)

STREAM_MODES = ["updates", "messages", "custom"]
OOPS = "Something went wrong on our side. Try again."
_INTERRUPT = "__interrupt__"


def sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n".encode()


class _Mapper:
    """Turns v2 stream chunks into SSE bytes. Holds whether explain text was already streamed."""

    def __init__(self) -> None:
        self.streamed_text = False

    def __call__(self, chunk: dict) -> Iterator[bytes]:
        kind, data = chunk["type"], chunk["data"]
        if kind == "updates":
            yield from (sse("node", {"name": name}) for name in data if name != _INTERRUPT)
        elif kind == "custom":
            yield sse(data["type"], {k: v for k, v in data.items() if k != "type"})
        elif kind == "messages":
            yield from self._token(*data)

    def _token(self, message: Any, metadata: dict) -> Iterator[bytes]:
        # explain calls its model with the nostream tag, so today only the node's returned message
        # (outcome first) arrives here. The guard stays so a model that does stream is never sent twice:
        # model text arrives first, and the node's copy only counts when the model streamed nothing.
        # `ls_integration == "langgraph"` marks the node's copy; it is undocumented metadata,
        # observed on langgraph 1.2.25. Recheck test_explain_text_streams_once after upgrades.
        if metadata.get("langgraph_node") != "explain" or not message.text:
            return
        from_model = isinstance(message, AIMessageChunk) or metadata.get("ls_integration") != "langgraph"
        if from_model or not self.streamed_text:
            self.streamed_text = True
            yield sse("token", {"text": message.text})


def _ending(graph, config: dict) -> bytes:
    state = graph.get_state(config)
    if state.interrupts:
        return sse("approval", dict(state.interrupts[0].value))
    edits = [e.model_dump(mode="json") for e in state.values.get("edits", [])]
    return sse("done", {"outcome": state.values.get("outcome"), "edits": edits})


def graph_events(graph, input: Any, config: dict) -> Iterator[bytes]:
    """Stream one run as SSE. Ends with `approval`, `done` or `error`."""
    try:
        mapper = _Mapper()
        for chunk in graph.stream(input, config, stream_mode=STREAM_MODES, version="v2"):
            yield from mapper(chunk)
        yield _ending(graph, config)
    except Exception:
        logger.exception("lab run failed")
        yield sse("error", {"detail": OOPS})
