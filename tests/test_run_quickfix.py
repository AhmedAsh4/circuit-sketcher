"""The E1 arm 1 target: importable without keys, shapes a run's result for the evaluators."""
import pytest
from langchain_core.messages import AIMessage

from circuit_sketcher.circuit.schema import Circuit
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from evals import run_quickfix
from evals.evaluators.code import edit_ops, fault_fixed, rules_clean, sim_ok
from evals.prices import PRICES_PER_MTOK

LED_FAULT = "circuitjs/led_no_resistor.xml"
REF = {"expected_codes": ["LED_NO_RESISTOR"]}


@pytest.fixture
def led_fault(fixture_text) -> Circuit:
    return import_circuitjs(fixture_text(LED_FAULT)).circuit


def test_a_fix_run_is_shaped_for_the_evaluators(make_lab, led_fault):
    out = run_quickfix.run_once(make_lab(), led_fault)
    assert set(out) == {"issues", "sim_error", "ops", "rounds", "outcome", "cost_usd_equiv", "latency_s"}
    assert out["rounds"] == 1 and out["outcome"] == "Fixed and checked by simulation."
    assert len(out["ops"]) == 2 and out["sim_error"] is None
    assert out["cost_usd_equiv"] == 0 and out["latency_s"] >= 0
    assert fault_fixed(out, REF)["score"] == 1 and rules_clean(out)["score"] == 1
    assert sim_ok(out)["score"] == 1 and edit_ops(out)["score"] == 2


def test_a_run_with_no_proposal_is_not_fixed(make_lab, led_fault):
    # A model that proposes nothing leaves the fault in place.
    out = run_quickfix.run_once(make_lab(responses=[AIMessage(content="I cannot help.")]), led_fault)
    assert fault_fixed(out, REF)["score"] == 0 and out["ops"] == []


def test_usage_is_priced_per_model(monkeypatch):
    monkeypatch.setitem(PRICES_PER_MTOK, "m1", (1.0, 4.0))
    usage = {"m1": {"input_tokens": 1_000_000, "output_tokens": 250_000, "total_tokens": 1_250_000}}
    assert run_quickfix.price_usage(usage) == pytest.approx(2.0)
    assert run_quickfix.price_usage({}) == 0


def test_an_unpriced_model_in_usage_raises():
    with pytest.raises(KeyError):
        run_quickfix.price_usage({"unpriced": {"input_tokens": 1, "output_tokens": 1}})


def test_the_runner_checks_prices_before_spending_model_calls(monkeypatch):
    monkeypatch.setitem(PRICES_PER_MTOK, "gemini-x", (1.0, 4.0))
    run_quickfix.require_prices(["google_genai:gemini-x", "gemini-x"])
    with pytest.raises(SystemExit, match="llama-y"):
        run_quickfix.require_prices(["google_genai:gemini-x", "groq:llama-y"])
