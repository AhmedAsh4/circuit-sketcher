import copy
import uuid
from pathlib import Path

import pytest

LED = {"schema_version": 1, "components": [
    {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 9}},
    {"id": "R1", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": "470"}},
    {"id": "D1", "kind": "led", "pins": {"a": "n1", "k": "0"}, "params": {"vf": 2.0, "if_max": 0.02}},
]}

RC = {"schema_version": 1, "components": [
    {"id": "V1", "kind": "vsource", "pins": {"p": "in", "n": "0"}, "params": {"ac": 1}},
    {"id": "R1", "kind": "resistor", "pins": {"a": "in", "b": "out"}, "params": {"r": "1k"}},
    {"id": "C1", "kind": "capacitor", "pins": {"a": "out", "b": "0"}, "params": {"c": "159n"}},
]}

LED_RATED = {**LED, "components": [
    LED["components"][0],
    {**LED["components"][1], "rating": {"power_w": 0.25}},
    LED["components"][2],
]}

# Op-amp astable (comparator with RC feedback), rails +5 V / -5 V.
ASTABLE = {"schema_version": 1, "components": [
    {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 5}},
    {"id": "V2", "kind": "vsource", "pins": {"p": "0", "n": "vee"}, "params": {"dc": 5}},
    {"id": "U1", "kind": "opamp", "pins": {"inp": "inp", "inn": "inn", "out": "out", "vcc": "vcc", "vee": "vee"}, "params": {}},
    {"id": "R1", "kind": "resistor", "pins": {"a": "out", "b": "inn"}, "params": {"r": "10k"}},
    {"id": "C1", "kind": "capacitor", "pins": {"a": "inn", "b": "0"}, "params": {"c": "10n"}},
    {"id": "R2", "kind": "resistor", "pins": {"a": "out", "b": "inp"}, "params": {"r": "10k"}},
    {"id": "R3", "kind": "resistor", "pins": {"a": "inp", "b": "0"}, "params": {"r": "10k"}},
]}

FIXTURES = Path(__file__).parent / "fixtures"
# The owner's shell may hold these for the baseline and the recordings; unit tests must never trace.
TRACING_VARS = ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING_V2", "LANGSMITH_API_KEY",
                "LANGCHAIN_API_KEY")


@pytest.fixture(autouse=True)
def no_tracing(request, monkeypatch):
    """Clear the LangSmith env for every test not marked `network`. langsmith caches env reads, so the
    cache is cleared on both sides of the test."""
    if request.node.get_closest_marker("network"):
        yield
        return
    from langsmith import utils

    for name in TRACING_VARS:
        monkeypatch.delenv(name, raising=False)
    utils.get_env_var.cache_clear()
    yield
    utils.get_env_var.cache_clear()


@pytest.fixture
def led_circuit():
    from circuit_sketcher.circuit.schema import Circuit
    return Circuit.model_validate(copy.deepcopy(LED))


@pytest.fixture
def rc_circuit():
    from circuit_sketcher.circuit.schema import Circuit
    return Circuit.model_validate(copy.deepcopy(RC))


@pytest.fixture
def led_circuit_rated():
    from circuit_sketcher.circuit.schema import Circuit
    return Circuit.model_validate(copy.deepcopy(LED_RATED))


@pytest.fixture
def astable_circuit():
    from circuit_sketcher.circuit.schema import Circuit
    return Circuit.model_validate(copy.deepcopy(ASTABLE))


@pytest.fixture
def make():
    from circuit_sketcher.circuit.schema import Circuit

    def _make(rows):
        return Circuit.model_validate({
            "schema_version": 1,
            "components": [{"id": i, "kind": k, "pins": p, "params": q} for i, k, p, q in rows],
        })
    return _make


@pytest.fixture
def fixture_text():
    def _read(name: str) -> str:
        return (FIXTURES / name).read_text(encoding="utf-8")
    return _read


@pytest.fixture
def cfg():
    """A run config with a fresh thread per test."""
    return {"configurable": {"thread_id": uuid.uuid4().hex}}


@pytest.fixture
def make_lab():
    """Build the lab graph on scripted models, an in-memory checkpointer and `ok_sim` by default."""
    from langgraph.checkpoint.memory import InMemorySaver

    from circuit_sketcher.agents.quickfix import build_quickfix
    from circuit_sketcher.graph.graph import build_lab_graph, lab_serde
    from tests.fakes import ScriptedChatModel, ok_sim, proposal_message

    def _make(responses=None, fallback=None, sim=ok_sim, explain=None, checkpointer=None):
        primary = ScriptedChatModel(responses=[proposal_message()] if responses is None else responses)
        backup = None if fallback is None else ScriptedChatModel(responses=fallback)
        return build_lab_graph(quickfix=build_quickfix(primary, backup), explain_model=explain, sim=sim,
                               checkpointer=checkpointer or InMemorySaver(serde=lab_serde()))
    return _make


@pytest.fixture
def lab(make_lab):
    return make_lab()
