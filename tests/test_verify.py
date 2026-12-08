"""The verify subgraph: one check of an edited circuit, a verdict and a SimSummary."""
import re

from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from circuit_sketcher.graph.subgraphs.verify import build_verify
from tests.fakes import down_sim, ok_sim


def _verify(sim, fixture_text, name):
    circuit = import_circuitjs(fixture_text(f"circuitjs/{name}.xml")).circuit
    return build_verify(sim).invoke({"circuit": circuit, "issues": [], "sims": {}, "verdict": None})


def test_fixed_led_with_a_running_sim_passes(fixture_text):
    out = _verify(ok_sim, fixture_text, "led_ok")
    assert out["verdict"] == "pass"
    assert list(out["sims"]) == [out["sim_id"]]
    assert re.fullmatch(r"[0-9a-f]{32}", out["sim_id"])
    summary = out["sims"][out["sim_id"]]
    assert summary.ok and summary.error is None and summary.issue_codes == []


def test_led_without_resistor_fails(fixture_text):
    out = _verify(ok_sim, fixture_text, "led_no_resistor")
    assert out["verdict"] == "fail"
    assert "LED_NO_RESISTOR" in [i.code for i in out["issues"]]
    assert out["sims"][out["sim_id"]].issue_codes == ["LED_NO_RESISTOR"]


def test_sim_error_is_unverified(fixture_text):
    out = _verify(down_sim, fixture_text, "led_ok")
    assert out["verdict"] == "unverified"
    summary = out["sims"][out["sim_id"]]
    assert not summary.ok and "not reachable" in summary.error


def test_no_sim_is_unverified(fixture_text):
    assert _verify(None, fixture_text, "led_ok")["verdict"] == "unverified"


def test_each_verify_writes_a_new_sim_id(fixture_text):
    first = _verify(ok_sim, fixture_text, "led_ok")["sim_id"]
    assert _verify(ok_sim, fixture_text, "led_ok")["sim_id"] != first
