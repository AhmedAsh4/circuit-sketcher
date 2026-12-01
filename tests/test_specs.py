# The op-amp astable (fixture circuit `astable_circuit`) measured 4549.6 Hz on the worker with
# Tran(step=1e-7, stop=5e-3); theory gives 4551 Hz. The committed fixture uses the coarser
# Tran(step=2e-6, stop=4e-3) so the raw file stays under 1 MB.
import math

import pytest

from circuit_sketcher.circuit.netlist import Ac, Op, Tran
from circuit_sketcher.circuit.schema import (
    AcCutoff, Current, DcVoltage, DutyCycle, Frequency, GainDb, PowerMargin, Spec,
)
from circuit_sketcher.circuit.specs import SpecError, analyses_for, evaluate_spec
from circuit_sketcher.sim.parse import Plot, SimResult, parse_raw_ascii, sim_result

ASTABLE_HZ = 4549.6


def spec(*targets):
    return Spec(targets=tuple(targets))


def ac_plot(freqs, vin, vout):
    return Plot(name="AC Analysis", complex=True, variables=("frequency", "v(in)", "v(out)"),
                data={"frequency": [complex(f) for f in freqs],
                      "v(in)": [complex(v) for v in vin], "v(out)": [complex(v) for v in vout]})


def tran_plot(times, values):
    return Plot(name="Transient Analysis", complex=False, variables=("time", "v(out)"),
                data={"time": [complex(t) for t in times], "v(out)": [complex(v) for v in values]})


def square_wave(period_samples=100, high_samples=25, periods=20, dt=1e-5):
    n = period_samples * periods
    return tran_plot([k * dt for k in range(n)], [1.0 if k % period_samples < high_samples else 0.0 for k in range(n)])


def test_rc_cutoff_about_1khz(rc_circuit, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("rc_ac.raw")))
    [res] = evaluate_spec(rc_circuit, spec(AcCutoff(in_node="in", out_node="out", target_hz=1000, tol=0.05)), r)
    assert res.passed and math.isclose(res.measured, 1001, rel_tol=0.02)


def test_rc_gain_at_cutoff_is_minus_3_db(rc_circuit, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("rc_ac.raw")))
    [res] = evaluate_spec(rc_circuit, spec(GainDb(in_node="in", out_node="out", freq_hz=1001, target_db=-3.0, tol_db=0.2)), r)
    assert res.passed and math.isclose(res.measured, -3.0, abs_tol=0.1)


def test_gain_outside_the_sweep_is_a_failed_result_not_a_crash(rc_circuit, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("rc_ac.raw")))
    [res] = evaluate_spec(rc_circuit, spec(GainDb(in_node="in", out_node="out", freq_hz=5e8, target_db=0.0, tol_db=1.0)), r)
    assert not res.passed and res.measured is None


def test_led_current_and_margin(led_circuit_rated, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("led_op.raw")))
    res = evaluate_spec(led_circuit_rated, spec(Current(component="D1", target=0.015, tol=0.1),
                                                PowerMargin(component="R1", min_ratio=2.0)), r)
    assert 0.013 < res[0].measured < 0.016
    assert res[1].passed


def test_power_margin_without_rating_fails_with_a_reason(led_circuit, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("led_op.raw")))
    [res] = evaluate_spec(led_circuit, spec(PowerMargin(component="R1", min_ratio=2.0)), r)
    assert not res.passed and res.detail == "no power rating"


def test_dc_voltage(led_circuit, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("led_op.raw")))
    ok, bad, ground = evaluate_spec(led_circuit, spec(DcVoltage(node="vcc", target=9.0, tol=0.01),
                                                     DcVoltage(node="n1", target=5.0, tol=0.01),
                                                     DcVoltage(node="0", target=0.0, tol=0.01)), r)
    assert ok.passed and not bad.passed and ground.passed


def test_astable_frequency(astable_circuit, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("astable_tran.raw")))
    [res] = evaluate_spec(astable_circuit, spec(Frequency(node="out", target_hz=ASTABLE_HZ, tol=0.15)), r)
    assert res.passed and math.isclose(res.measured, ASTABLE_HZ, rel_tol=0.15)


def test_astable_duty_cycle_is_about_half(astable_circuit, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("astable_tran.raw")))
    [res] = evaluate_spec(astable_circuit, spec(DutyCycle(node="out", target=0.5, tol=0.05)), r)
    assert res.passed


def test_square_wave_frequency_and_duty(astable_circuit):
    r = SimResult(op=None, ac=None, tran=square_wave())
    freq, duty = evaluate_spec(astable_circuit, spec(Frequency(node="out", target_hz=1000, tol=0.01),
                                                    DutyCycle(node="out", target=0.25, tol=0.02)), r)
    assert freq.passed and math.isclose(freq.measured, 1000, rel_tol=1e-3)
    assert duty.passed and math.isclose(duty.measured, 0.25, abs_tol=2e-3)


def test_flat_signal_has_no_frequency(astable_circuit):
    r = SimResult(op=None, ac=None, tran=tran_plot([k * 1e-5 for k in range(500)], [1.0] * 500))
    [res] = evaluate_spec(astable_circuit, spec(Frequency(node="out", target_hz=1000, tol=0.1)), r)
    assert not res.passed and res.measured is None


def test_no_crossing(rc_circuit):
    freqs = [10 ** (k / 50) for k in range(351)]
    r = SimResult(op=None, ac=ac_plot(freqs, [1] * 351, [1] * 351), tran=None)
    [res] = evaluate_spec(rc_circuit, spec(AcCutoff(in_node="in", out_node="out", target_hz=1000, tol=0.1)), r)
    assert not res.passed and res.measured is None
    assert res.detail == "no -3 dB crossing in 1 Hz to 10 MHz"


def test_highpass_cutoff(rc_circuit):
    fc = 1000.0
    freqs = [10 ** (k / 50) for k in range(351)]
    vout = [complex(0, f / fc) / complex(1, f / fc) for f in freqs]
    r = SimResult(op=None, ac=ac_plot(freqs, [1] * 351, vout), tran=None)
    [res] = evaluate_spec(rc_circuit, spec(AcCutoff(in_node="in", out_node="out", target_hz=fc, tol=0.02, response="highpass")), r)
    assert res.passed and math.isclose(res.measured, fc, rel_tol=0.01)


def test_missing_simulation_data_is_a_failed_result(rc_circuit):
    [res] = evaluate_spec(rc_circuit, spec(AcCutoff(in_node="in", out_node="out", target_hz=1000, tol=0.1)),
                          SimResult(op=None, ac=None, tran=None))
    assert not res.passed and res.measured is None


def test_ac_target_without_ac_source_is_spec_error(led_circuit):
    with pytest.raises(SpecError, match="AC magnitude") as e:
        analyses_for(led_circuit, spec(AcCutoff(in_node="vcc", out_node="n1", target_hz=1e3, tol=0.1)))
    assert e.value.target_index == 0


def test_unknown_node_is_spec_error(rc_circuit):
    with pytest.raises(SpecError, match="'nope'"):
        analyses_for(rc_circuit, spec(AcCutoff(in_node="nope", out_node="out", target_hz=1e3, tol=0.1)))


def test_missing_component_is_spec_error(led_circuit):
    with pytest.raises(SpecError, match="component 'D9'") as e:
        analyses_for(led_circuit, spec(DcVoltage(node="vcc", target=9, tol=0.1), Current(component="D9", target=0.01, tol=0.1)))
    assert e.value.target_index == 1


def test_current_on_a_capacitor_is_spec_error(rc_circuit):
    with pytest.raises(SpecError, match="current"):
        analyses_for(rc_circuit, spec(Current(component="C1", target=0.01, tol=0.1)))


def test_analyses_for_op_targets_are_deduplicated(led_circuit_rated):
    targets = spec(Current(component="D1", target=0.015, tol=0.1), PowerMargin(component="R1", min_ratio=2.0),
                   DcVoltage(node="n1", target=2.0, tol=0.1))
    assert analyses_for(led_circuit_rated, targets) == [Op()]


def test_analyses_for_ac_and_frequency(rc_circuit, astable_circuit):
    assert analyses_for(rc_circuit, spec(AcCutoff(in_node="in", out_node="out", target_hz=1e3, tol=0.1))) == [Ac()]
    assert analyses_for(astable_circuit, spec(Frequency(node="out", target_hz=1000, tol=0.1))) == [Tran(step=1 / 200_000, stop=0.02)]


def test_duty_cycle_needs_a_frequency_target(astable_circuit):
    with pytest.raises(SpecError, match="frequency"):
        analyses_for(astable_circuit, spec(DutyCycle(node="out", target=0.5, tol=0.05)))
    got = analyses_for(astable_circuit, spec(Frequency(node="out", target_hz=1000, tol=0.1), DutyCycle(node="out", target=0.5, tol=0.05)))
    assert got == [Tran(step=1 / 200_000, stop=0.02)]
