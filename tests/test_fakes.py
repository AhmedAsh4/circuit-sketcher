"""ScriptedChatModel: the fake every agent and graph test builds on."""

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel

from tests.fakes import ScriptedChatModel


def _tool_call(name: str, args: dict, call_id: str = "call-1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def test_returns_scripted_messages_in_order():
    model = ScriptedChatModel(responses=[AIMessage(content="one"), AIMessage(content="two")])

    first = model.invoke([HumanMessage(content="hi")])
    second = model.invoke([HumanMessage(content="hi")])

    assert [first.content, second.content] == ["one", "two"]
    assert model.calls == 2


def test_raises_scripted_exception_and_counts_the_call():
    model = ScriptedChatModel(responses=[TimeoutError("boom"), AIMessage(content="ok")])

    with pytest.raises(TimeoutError, match="boom"):
        model.invoke([HumanMessage(content="hi")])

    assert model.invoke([HumanMessage(content="hi")]).content == "ok"
    assert model.calls == 2


def test_raises_when_script_is_exhausted():
    model = ScriptedChatModel(responses=[AIMessage(content="only")])
    model.invoke([HumanMessage(content="hi")])

    with pytest.raises(AssertionError, match="script"):
        model.invoke([HumanMessage(content="hi")])


def test_does_not_consume_the_callers_list():
    script = [AIMessage(content="one")]
    ScriptedChatModel(responses=script).invoke([HumanMessage(content="hi")])

    assert len(script) == 1


def test_bind_tools_returns_self():
    model = ScriptedChatModel(responses=[])

    assert model.bind_tools([]) is model


def test_create_agent_runs_one_tool_call_then_a_final_answer():
    @tool
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    model = ScriptedChatModel(
        responses=[_tool_call("add", {"a": 2, "b": 3}), AIMessage(content="the sum is 5")]
    )
    agent = create_agent(model=model, tools=[add])

    result = agent.invoke({"messages": [HumanMessage(content="2 + 3?")]})

    tool_messages = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert [m.content for m in tool_messages] == ["5"]
    assert result["messages"][-1].content == "the sum is 5"
    assert model.calls == 2


def test_create_agent_supports_response_format():
    class Verdict(BaseModel):
        ok: bool
        note: str

    model = ScriptedChatModel(
        responses=[_tool_call("Verdict", {"ok": True, "note": "fine"})]
    )
    agent = create_agent(model=model, tools=[], response_format=Verdict)

    result = agent.invoke({"messages": [HumanMessage(content="check")]})

    assert result["structured_response"] == Verdict(ok=True, note="fine")
