"""Test doubles for agent and graph tests."""

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr


class ScriptedChatModel(BaseChatModel):
    """A chat model that replays a fixed script, one item per call.

    Each item is an AIMessage (returned) or an Exception (raised). Tool
    binding is a no-op, so the script alone decides which tools get called.
    """

    responses: list[Any]  # AIMessage or Exception; Any skips pydantic coercion of exceptions
    calls: int = 0
    _script: list[Any] = PrivateAttr(default_factory=list)

    def model_post_init(self, __context: Any) -> None:
        self._script = list(self.responses)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedChatModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        assert self._script, "script exhausted: the model was called more often than scripted"
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])
