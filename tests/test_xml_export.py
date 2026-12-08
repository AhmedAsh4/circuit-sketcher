import pytest

from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuit.schema import Box
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from evals.templates import TEMPLATES


def round_trip(c):
    return import_circuitjs(export_circuitjs(c)).circuit


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_round_trip_templates(name):
    assert netlist_match(round_trip(TEMPLATES[name]), TEMPLATES[name])


@pytest.mark.parametrize("name", ["led_ok", "rc_lowpass_ac", "divider_dc", "noninverting_amp",
                                  "rail_5v", "switch_open", "switch_closed", "dc_source_with_bias"])
def test_round_trip_captured(fixture_text, name):
    first = import_circuitjs(fixture_text(f"circuitjs/{name}.xml")).circuit
    assert netlist_match(round_trip(first), first)


def test_layout_kept(fixture_text):
    first = import_circuitjs(fixture_text("circuitjs/led_ok.xml")).circuit
    boxes = lambda c: sorted(tuple(b.model_dump().values()) for b in c.layout.values())
    assert boxes(round_trip(first)) == boxes(first)


def test_layout_that_merges_nodes_is_re_placed(led_circuit):
    # Plan 3b Task 3: parts whose posts put two nodes on one point are placed again instead of raising.
    shared = {cid: Box(x1=0, y1=0, x2=0, y2=64 + 64 * k) for k, cid in enumerate(c.id for c in led_circuit.components)}
    c = led_circuit.model_copy(update={"layout": shared})
    assert netlist_match(round_trip(c), c)


def test_header_and_root(led_circuit):
    xml = export_circuitjs(led_circuit)
    assert xml.startswith('<cir f="1" ts="0.000005" ic="10.2" cb="50" pb="50" vr="5" mts="5e-11">')


def test_hidden_and_unsupported_not_drawn(fixture_text):
    c = import_circuitjs(fixture_text("circuitjs/noninverting_amp.xml")).circuit
    xml = export_circuitjs(c.model_copy(update={"unsupported": ("Fuse at (0,0)",)}))
    assert xml.count("<v ") == 1 and 'ma="12"' in xml and 'mi="-12"' in xml and "Fuse" not in xml


def test_switch_state_and_bjt(make):
    c = make([("V1", "vsource", {"p": "a", "n": "0"}, {"dc": 5}), ("S1", "switch", {"a": "a", "b": "b"}, {"closed": False}),
              ("R1", "resistor", {"a": "b", "b": "c"}, {"r": 1000}),
              ("Q1", "npn", {"c": "c", "b": "b", "e": "0"}, {"beta": 120})])
    back = round_trip(c)
    assert netlist_match(back, c)
    assert back.component("S1").params == {"closed": False} and back.component("Q1").params == {"beta": 120.0}
