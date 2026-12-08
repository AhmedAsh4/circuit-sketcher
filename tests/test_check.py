import time

from circuit_sketcher.check import run_check
from circuit_sketcher.sim.client import SimError
from circuit_sketcher.sim.parse import SimResult

EMPTY = '<cir f="1" ts="0.000005" ic="10.2" cb="50" pb="50" vr="5" mts="5e-11"/>'


def test_static_error_skips_sim(fixture_text):
    called = []
    r = run_check(fixture_text("circuitjs/led_no_resistor.xml"), sim=lambda c: called.append(1))
    assert [i.code for i in r.issues] == ["LED_NO_RESISTOR"] and called == []


def test_sim_down_still_returns(fixture_text):
    def boom(c):
        raise SimError("worker unreachable")
    r = run_check(fixture_text("circuitjs/led_ok.xml"), sim=boom)
    assert r.sim_ok is False and "unreachable" in r.sim_error


def test_slow_sim_respects_budget(fixture_text):
    def slow(c):
        time.sleep(5)
    t = time.monotonic()
    r = run_check(fixture_text("circuitjs/led_ok.xml"), sim=slow, sim_budget_s=0.5)
    assert time.monotonic() - t < 1.0 and r.sim_ok is False


def test_unsupported_neighbours_not_floating(fixture_text):
    codes = [i.code for i in run_check(fixture_text("circuitjs/unsupported_middle.xml"), sim=None).issues]
    assert "UNSUPPORTED_PART" in codes and "FLOATING_NODE" not in codes


def test_unsupported_neighbours_not_floating_after_sim(fixture_text):
    ok = SimResult(op={}, ac=None, tran=None)
    r = run_check(fixture_text("circuitjs/unsupported_middle.xml"), sim=lambda c: ok)
    codes = [i.code for i in r.issues]
    assert r.sim_ok is True and "UNSUPPORTED_PART" in codes and "FLOATING_NODE" not in codes


def test_empty_circuit():
    assert run_check(EMPTY, sim=None).issues == []


def test_sim_issues_added(fixture_text):
    # A fake operating point with 50 mA through D1, over its 10 mA rating.
    fake = SimResult(op={"@d_d1[id]": 0.05}, ac=None, tran=None)
    r = run_check(fixture_text("circuitjs/led_ok.xml"), sim=lambda c: fake)
    assert [i.code for i in r.issues] == ["OVER_RATING_CURRENT"] and r.sim_ok is True and r.sim_error is None


def test_no_source_skips_sim():
    called = []
    xml = '<cir><r x="0 0 0 64" f="0" r="1000"/><g x="0 64 0 96" f="0"/></cir>'
    r = run_check(xml, sim=lambda c: called.append(1))
    assert called == [] and r.sim_ok is False and r.sim_error is None


def test_check_circuit_matches_run_check_issues(led_circuit, fixture_text):
    from circuit_sketcher.check import check_circuit
    direct = check_circuit(led_circuit, sim=None)
    via_xml = run_check(fixture_text("circuitjs/led_ok.xml"), sim=None)
    assert direct.issues == via_xml.issues and direct.sim_ok is False
