"""The Gemini wrapper must hand Gemini the real op schema, unions included."""
from circuit_sketcher.agents.models import _Gemini, _model_from_env
from circuit_sketcher.graph.state import Proposal
from circuit_sketcher.tools.check import check_edits


def test_gemini_tools_keep_the_op_union(monkeypatch):
    monkeypatch.setenv("PROBE_MODEL", "google_genai:gemini-test")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    model = _model_from_env("PROBE_MODEL")
    assert isinstance(model, _Gemini)

    bound = model.bind_tools([check_edits, Proposal], tool_choice="any")

    [tool] = bound.kwargs["tools"]
    decls = {d.name: d.parameters_json_schema for d in tool.function_declarations}
    assert set(decls) == {"check_edits", "Proposal"}
    assert "runtime" not in decls["check_edits"]["properties"]
    for schema in decls.values():
        assert "oneOf" in schema["properties"]["ops"]["items"]
    assert bound.kwargs["tool_choice"] == "any"
