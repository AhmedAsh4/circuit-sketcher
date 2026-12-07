"""Online feedback to LangSmith, the price table, and how the lab graph feeds them."""
import logging

import pytest
from langgraph.types import Command

from circuit_sketcher import feedback
from circuit_sketcher.api.runs import _run_config
from circuit_sketcher.circuit.schema import Issue
from circuit_sketcher.feedback import record_feedback
from evals.prices import PRICES_PER_MTOK, cost_usd_equiv


LED_FAULT = "circuitjs/led_no_resistor.xml"


def issue(code: str, severity: str = "error") -> Issue:
    return Issue(code=code, severity=severity, components=(), nodes=(), message="m")


class FakeClient:
    def __init__(self, error: Exception | None = None):
        self.calls: list[tuple] = []
        self.error = error

    def create_feedback(self, run_id, key, *, score=None, **kwargs):
        if self.error is not None:
            raise self.error
        self.calls.append((run_id, key, score))


@pytest.fixture
def tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")


def scores(client: FakeClient) -> dict[str, float]:
    assert {c[0] for c in client.calls} <= {"run-1"}
    return {key: score for _, key, score in client.calls}


def test_pass_writes_three_scores_to_the_root_run(tracing):
    client = FakeClient()
    record_feedback("run-1", "pass", {"LED_NO_RESISTOR"}, [], client=client)
    assert len(client.calls) == 3
    assert scores(client) == {"fault_fixed": 1, "rules_clean": 1, "verified": 1}


def test_fail_with_the_fault_still_there_scores_zero(tracing):
    client = FakeClient()
    record_feedback("run-1", "fail", {"LED_NO_RESISTOR"}, [issue("LED_NO_RESISTOR")], client=client)
    assert scores(client) == {"fault_fixed": 0, "rules_clean": 0, "verified": 0}


def test_another_error_leaves_the_fault_fixed_but_not_clean(tracing):
    client = FakeClient()
    record_feedback("run-1", "fail", {"A"}, [issue("B")], client=client)
    assert scores(client) == {"fault_fixed": 1, "rules_clean": 0, "verified": 0}


def test_warnings_do_not_break_rules_clean(tracing):
    client = FakeClient()
    record_feedback("run-1", "pass", {"A"}, [issue("W", "warning")], client=client)
    assert scores(client)["rules_clean"] == 1


def test_unverified_is_not_verified(tracing):
    client = FakeClient()
    record_feedback("run-1", "unverified", {"A"}, [], client=client)
    assert scores(client)["verified"] == 0


def test_no_run_id_writes_nothing(tracing):
    client = FakeClient()
    record_feedback(None, "pass", set(), [], client=client)
    assert client.calls == []


@pytest.mark.parametrize("value", [None, "", "false", "0"])
def test_tracing_off_writes_nothing_and_builds_no_client(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    else:
        monkeypatch.setenv("LANGSMITH_TRACING", value)
    monkeypatch.setattr(feedback, "Client", lambda: pytest.fail("a client was built with tracing off"))
    client = FakeClient()
    record_feedback("run-1", "pass", set(), [], client=client)
    record_feedback("run-1", "pass", set(), [])
    assert client.calls == []


def test_a_client_that_raises_is_logged_not_raised(tracing, caplog):
    with caplog.at_level(logging.WARNING):
        record_feedback("run-1", "pass", set(), [], client=FakeClient(error=RuntimeError("boom")))
    assert "boom" in caplog.text


def test_a_client_that_cannot_be_built_is_logged_not_raised(tracing, monkeypatch, caplog):
    def broken():
        raise RuntimeError("no key")
    monkeypatch.setattr(feedback, "Client", broken)
    with caplog.at_level(logging.WARNING):
        record_feedback("run-1", "pass", set(), [])
    assert "no key" in caplog.text


# Prices

def test_cost_of_a_million_input_tokens_is_the_input_price(monkeypatch):
    monkeypatch.setitem(PRICES_PER_MTOK, "test-model", (0.5, 2.0))
    assert cost_usd_equiv({"input_tokens": 1_000_000, "output_tokens": 0}, "test-model") == 0.5


def test_cost_adds_input_and_output(monkeypatch):
    monkeypatch.setitem(PRICES_PER_MTOK, "test-model", (0.5, 2.0))
    usage = {"input_tokens": 2_000_000, "output_tokens": 500_000}
    assert cost_usd_equiv(usage, "test-model") == pytest.approx(2.0)


def test_an_unpriced_model_raises_instead_of_costing_zero():
    with pytest.raises(KeyError, match="no-such-model"):
        cost_usd_equiv({"input_tokens": 1, "output_tokens": 1}, "no-such-model")


# The graph feeds record_feedback

@pytest.fixture
def recorded(monkeypatch):
    calls = []
    monkeypatch.setattr("circuit_sketcher.graph.graph.record_feedback",
                        lambda *args, **kwargs: calls.append((args, kwargs)))
    return calls


def _fix_run(lab, fixture_text, cfg):
    lab.invoke({"circuitjs": fixture_text(LED_FAULT), "request": "fix"}, cfg)
    return lab.invoke(Command(resume={"type": "approve"}), cfg)


def test_verify_sends_the_verdict_to_the_root_run(lab, fixture_text, cfg, recorded):
    cfg["configurable"]["root_run_id"] = "root-1"
    _fix_run(lab, fixture_text, cfg)
    assert len(recorded) == 1
    (run_id, verdict, before, after), _ = recorded[0]
    assert (run_id, verdict) == ("root-1", "pass")
    assert before == {"LED_NO_RESISTOR"}
    assert [i for i in after if i.severity == "error"] == []


def test_without_a_root_run_id_the_graph_still_calls_with_none(lab, fixture_text, cfg, recorded):
    _fix_run(lab, fixture_text, cfg)
    assert recorded[0][0][0] is None


def test_the_api_names_the_root_run_for_the_graph():
    config = _run_config("t1")
    assert config["configurable"]["root_run_id"] == str(config["run_id"])


# Studio

def test_langgraph_json_loads_the_lab_graph_the_way_the_dev_server_does(monkeypatch):
    """The loader reads the module dict (not module __getattr__), so dev_graph must be a real attribute."""
    import json
    from pathlib import Path

    graph_module = pytest.importorskip("circuit_sketcher.graph.graph")
    loader = pytest.importorskip("langgraph_api.graph")
    from langgraph.graph.state import CompiledStateGraph

    from tests.fakes import ScriptedChatModel

    root = Path(__file__).resolve().parent.parent
    config = json.loads((root / "langgraph.json").read_text(encoding="utf-8"))
    module, variable = config["graphs"]["lab"].rsplit(":", 1)
    monkeypatch.setattr(graph_module, "primary_model", lambda: ScriptedChatModel(responses=[]))
    monkeypatch.setattr(graph_module, "fallback_model", lambda: ScriptedChatModel(responses=[]))
    graph_module.dev_graph.cache_clear()

    factory = loader._graph_from_spec(loader.GraphSpec("lab", module=module, variable=variable))
    assert isinstance(factory(), CompiledStateGraph)
    graph_module.dev_graph.cache_clear()


def test_each_round_files_feedback_on_its_own_run(make_lab, fixture_text, recorded):
    """A round that fails and a later one that passes sit in two resume requests with two root ids."""
    from tests.fakes import proposal_message
    from tests.test_lab_graph import NO_OP

    lab = make_lab([proposal_message(NO_OP, call_id="p1"), proposal_message(call_id="p2")])
    configs = [_run_config("t1") for _ in range(3)]  # one thread, one fresh run config per request
    lab.invoke({"circuitjs": fixture_text(LED_FAULT), "request": "fix"}, configs[0])
    lab.invoke(Command(resume={"type": "approve"}), configs[1])
    lab.invoke(Command(resume={"type": "approve"}), configs[2])
    assert [(args[0], args[1]) for args, _ in recorded] == [
        (configs[1]["configurable"]["root_run_id"], "fail"),
        (configs[2]["configurable"]["root_run_id"], "pass"),
    ]
    assert configs[1]["configurable"]["root_run_id"] != configs[2]["configurable"]["root_run_id"]
