"""E2E API entrypoint: patches primary/fallback model with a repeating fake Quick Fix model."""
from __future__ import annotations

import argparse

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
import uvicorn

from circuit_sketcher.api import app as app_module
from tests.fakes import proposal_message


class _RepeatingScriptedModel(BaseChatModel):
    """Returns `proposal_message()` when tools are bound (quickfix), else a short explanation."""

    @property
    def _llm_type(self) -> str:
        return "scripted-e2e"

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=list(tools), **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if "tools" in kwargs:
            msg = proposal_message()
        else:
            msg = AIMessage(content="Added a 470 ohm series resistor to limit LED D1 current safely.")
        return ChatResult(generations=[ChatGeneration(message=msg)])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()

    model = _RepeatingScriptedModel()
    app_module.primary_model = lambda: model
    app_module.fallback_model = lambda: None
    uvicorn.run(app_module.app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
