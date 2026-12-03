import pytest

from circuit_sketcher.circuit.netlist import Ac, Op, Tran, UnsupportedInSim, build_netlist


def test_led_netlist_lines(led_circuit):
    lines = build_netlist(led_circuit, [Op()]).splitlines()
    assert lines[0] == "* circuit-sketcher"
    assert "V_V1 vcc 0 DC 9.0" in lines
    assert "R_R1 vcc n1 470.0" in lines
    assert "D_D1 n1 0 LED_D1" in lines
    assert any(l.startswith(".model LED_D1 D(IS=1e-22 N=1.679") for l in lines)  # 2.0 / (0.025852 * ln(1e20))
    assert ".op" in lines and lines[-1] == ".end"
    assert ".save all @d_d1[id] @r_r1[i]" in lines


def test_never_emits_dangerous_cards(led_circuit):
    n = build_netlist(led_circuit, [Op(), Ac(), Tran(step=1e-6, stop=1e-3)]).lower()
    for bad in (".control", ".include", ".lib", ".exec", ".endc"):
        assert bad not in n


def test_ac_card(led_circuit):
    assert ".ac dec 50 1.0 10000000.0" in build_netlist(led_circuit, [Ac()]).splitlines()


def test_tran_card(led_circuit):
    assert ".tran 1e-06 0.001" in build_netlist(led_circuit, [Tran(step=1e-6, stop=1e-3)]).splitlines()


def test_timer555_unsupported(make):
    pins = dict.fromkeys(("trig", "out", "reset", "ctrl", "thr", "dis", "vcc"), "n1") | {"gnd": "0"}
    with pytest.raises(UnsupportedInSim):
        build_netlist(make([("U1", "timer555", pins, {})]), [Op()])


def test_sine_and_pulse_sources(make):
    sine = make([("V1", "vsource", {"p": "a", "n": "0"}, {"sine": {"offset": 0, "amp": 1, "freq": 1000}})])
    assert "V_V1 a 0 SIN(0.0 1.0 1000.0)" in build_netlist(sine, [Op()]).splitlines()
    pulse = make([("V1", "vsource", {"p": "a", "n": "0"},
                   {"pulse": {"v1": 0, "v2": 5, "td": 0, "tr": 1e-9, "tf": 1e-9, "pw": 5e-4, "per": 1e-3}})])
    assert "V_V1 a 0 PULSE(0.0 5.0 0.0 1e-09 1e-09 0.0005 0.001)" in build_netlist(pulse, [Op()]).splitlines()


def test_ac_source_and_switch(make):
    c = make([("V1", "vsource", {"p": "in", "n": "0"}, {"ac": 1}),
              ("S1", "switch", {"a": "in", "b": "out"}, {"closed": True}),
              ("S2", "switch", {"a": "out", "b": "0"}, {"closed": False})])
    lines = build_netlist(c, [Ac()]).splitlines()
    assert "V_V1 in 0 AC 1.0" in lines
    assert "R_S1 in out 0.001" in lines
    assert "R_S2 out 0 1000000000.0" in lines


def test_opamp_subckt_once_and_bjt_models(make):
    amp = lambda u, o: (u, "opamp", {"inp": "a", "inn": o, "out": o, "vcc": "vcc", "vee": "vee"}, {})
    c = make([amp("U1", "x"), amp("U2", "y"),
              ("Q1", "npn", {"c": "x", "b": "y", "e": "0"}, {}),
              ("Q2", "pnp", {"c": "x", "b": "y", "e": "vcc"}, {})])
    n = build_netlist(c, [Op()])
    assert n.count(".subckt OPAMP") == 1
    assert "XU_U1 a x x vcc vee OPAMP" in n.splitlines()
    assert "Q_Q1 x y 0 QNPN" in n.splitlines()
    assert ".model QNPN NPN(IS=1e-14 BF=200 VAF=100)" in n.splitlines()
    assert ".model QPNP PNP(IS=1e-14 BF=200 VAF=100)" in n.splitlines()
    assert ".save all @q_q1[ic] @q_q2[ic]" in n.splitlines()
