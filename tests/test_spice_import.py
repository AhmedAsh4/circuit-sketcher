import pytest

from circuit_sketcher.circuit.spice_import import parse_spice_netlist


def by_id(c):
    return {x.id: x for x in c.components}


def test_plan_rc_example():
    c = parse_spice_netlist("R1 in out 1k\nC1 out 0 159n\nV1 in 0 AC 1\n.end")
    parts = by_id(c)
    assert len(c.components) == 3 and c.unsupported == ()
    assert parts["C1"].params["c"] == 159e-9 and parts["R1"].params["r"] == 1000
    assert parts["V1"].params == {"ac": 1.0}


def test_ground_aliases_map_to_zero():
    c = parse_spice_netlist("V1 a GND 5\nR1 a gnd 1k\nR2 a 0 1k")
    assert all("0" in x.pins.values() for x in c.components)
    assert c.nodes() == {"a", "0"}


def test_other_node_names_are_lowercased_and_sanitized():
    c = parse_spice_netlist("R1 Net-1 OUT.2 1k")
    assert by_id(c)["R1"].pins == {"a": "net_1", "b": "out_2"}


def test_ids_are_uppercased_and_trimmed_to_the_id_pattern():
    c = parse_spice_netlist("r1 a b 1k\nRload a b 1k\nR12345 a b 1k")
    assert sorted(by_id(c)) == ["R1", "R2", "R345"]


def test_colliding_ids_get_the_next_free_number():
    c = parse_spice_netlist("R1 a b 1k\nr1 b c 1k")
    assert sorted(by_id(c)) == ["R1", "R2"]


@pytest.mark.parametrize("token, expected", [("1M", 1e-3), ("2meg", 2e6), ("10pF", 1e-11), ("5mH", 5e-3), ("1.5k", 1500.0),
                                             ("2.2e3", 2200.0), ("1µ", 1e-6), ("100", 100.0)])
def test_spice_suffixes_follow_spice_rules(token, expected):
    c = parse_spice_netlist(f"R1 a b {token}")
    assert by_id(c)["R1"].params["r"] == pytest.approx(expected)


def test_sources():
    c = parse_spice_netlist("V1 a 0 5\nV2 b 0 DC 3 AC 1\nV3 c 0 SIN(0 1 1k)\nV4 d 0 PULSE(0 5 0 1n 1n 1m 2m)\nI1 e 0 DC 2m")
    p = by_id(c)
    assert p["V1"].params == {"dc": 5.0}
    assert p["V2"].params == {"dc": 3.0, "ac": 1.0}
    assert p["V3"].params == {"sine": {"offset": 0.0, "amp": 1.0, "freq": 1000.0}}
    assert p["V4"].params["pulse"]["per"] == pytest.approx(2e-3)
    assert p["I1"].kind == "isource" and p["I1"].params == {"dc": 0.002}


def test_diode_and_bjt_polarity_come_from_the_model_card():
    c = parse_spice_netlist(".model DM D\n.model QN NPN\n.model QP PNP\nD1 a k DM\nQ1 c b e QN\nQ2 c2 b2 e2 QP")
    p = by_id(c)
    assert p["D1"].kind == "diode" and p["D1"].pins == {"a": "a", "k": "k"}
    assert p["Q1"].kind == "npn" and p["Q1"].pins == {"c": "c", "b": "b", "e": "e"}
    assert p["Q2"].kind == "pnp"


def test_bjt_with_unknown_model_is_unsupported_not_guessed():
    c = parse_spice_netlist("Q1 c b e MYSTERY")
    assert c.components == () and len(c.unsupported) == 1 and "Q1" in c.unsupported[0]


def test_unsupported_elements_are_listed_and_subcircuit_bodies_skipped():
    c = parse_spice_netlist("R1 a 0 1k\nM1 d g s b NMOS\nX1 a b amp\n.subckt amp in out\nR9 in out 5\n.ends\n")
    assert [x.id for x in c.components] == ["R1"]
    assert len(c.unsupported) == 2 and c.unsupported[0].startswith("M1") and c.unsupported[1].startswith("X1")


def test_title_comments_continuations_and_inline_comments():
    c = parse_spice_netlist("My RC filter\n* a comment\nR1 a b\n+ 1k ; inline\nC1 b 0 1u\n.tran 1u 1m\n.end")
    assert c.title == "My RC filter"
    assert len(c.components) == 2 and by_id(c)["R1"].params["r"] == 1000 and c.unsupported == ()


def test_bad_or_non_positive_values_become_unsupported():
    c = parse_spice_netlist("R1 a b {RVAL}\nR2 a b -5\nR3 a b 1k")
    assert [x.id for x in c.components] == ["R3"] and len(c.unsupported) == 2


def test_empty_input_gives_an_empty_circuit():
    c = parse_spice_netlist("")
    assert c.components == () and c.unsupported == ()
