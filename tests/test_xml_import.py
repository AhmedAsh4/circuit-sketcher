import pytest

from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuit.rules import check_rules
from circuit_sketcher.circuitjs.xml_import import MAX_BYTES, CircuitJSImportError, import_circuitjs


def cjs(fixture_text, name):
    return fixture_text(f"circuitjs/{name}.xml")


def test_led_no_resistor_flags_the_led(fixture_text):
    r = import_circuitjs(cjs(fixture_text, "led_no_resistor"))
    assert [(i.code, i.components) for i in check_rules(r.circuit)] == [("LED_NO_RESISTOR", ("D1",))]
    assert "D1" in r.circuit.layout


def test_led_ok_matches_hand_built(fixture_text, led_circuit):
    assert netlist_match(import_circuitjs(cjs(fixture_text, "led_ok")).circuit, led_circuit)


def test_led_params(fixture_text):
    d = import_circuitjs(cjs(fixture_text, "led_ok")).circuit.component("D1")
    assert d.params == {"vf": 2.0, "if_max": 0.01, "color": "red"}


def test_ac_source(fixture_text):
    v = import_circuitjs(cjs(fixture_text, "rc_lowpass_ac")).circuit.component("V1")
    assert v.params["sine"]["freq"] == 1000 and v.params["ac"] == 5


def test_dc_source_with_bias(fixture_text):
    v = import_circuitjs(cjs(fixture_text, "dc_source_with_bias")).circuit.component("V1")
    assert v.params == {"dc": 6.5}


def test_rail_is_a_source_to_ground(fixture_text):
    c = import_circuitjs(cjs(fixture_text, "rail_5v")).circuit
    v = c.component("V1")
    assert v.params == {"dc": 5.0} and v.pins["n"] == "0"
    assert v.pins["p"] == c.component("R1").pins["a"]
    assert check_rules(c) == []


@pytest.mark.parametrize("name,closed", [("switch_open", False), ("switch_closed", True)])
def test_switch_state(fixture_text, name, closed):
    s = import_circuitjs(cjs(fixture_text, name)).circuit.component("S1")
    assert s.params == {"closed": closed}


def test_unsupported_part_reports_its_nodes(fixture_text):
    r = import_circuitjs(cjs(fixture_text, "unsupported_middle"))
    assert len(r.circuit.unsupported) == 1 and len(r.unsupported_nodes) == 2
    assert r.circuit.unsupported[0].startswith("Fuse at (224,96)")


def test_layout_box_from_x_attribute(fixture_text):
    box = import_circuitjs(cjs(fixture_text, "led_ok")).circuit.layout["R1"]
    assert (box.x1, box.y1, box.x2, box.y2) == (96, 96, 224, 96)


def test_deterministic(fixture_text):
    x = cjs(fixture_text, "divider_dc")
    assert import_circuitjs(x).circuit == import_circuitjs(x).circuit


def test_node_names(fixture_text):
    c = import_circuitjs(cjs(fixture_text, "divider_dc")).circuit
    assert c.component("V1").pins == {"n": "0", "p": "n1"}
    assert c.component("R2").pins == {"a": "n2", "b": "0"}


def test_live_state_ignored(fixture_text):
    x = cjs(fixture_text, "rc_lowpass_ac")
    assert 'vd="0"' in x
    assert import_circuitjs(x.replace('vd="0"', 'vd="-1.0915"')).circuit == import_circuitjs(x).circuit


@pytest.mark.parametrize("xml", [
    '<?xml version="1.0"?><!DOCTYPE cir [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><cir>&b;</cir>',
    '<?xml version="1.0"?><!DOCTYPE cir [<!ENTITY e SYSTEM "file:///etc/passwd">]><cir>&e;</cir>',
    "<html/>", "not xml", "",
    '<cir><r x="0 0 nope 0" f="0" r="1"/></cir>',
    '<cir><r x="0 0 16 0" f="0"/></cir>',
])
def test_hostile_or_bad_input(xml):
    with pytest.raises(CircuitJSImportError):
        import_circuitjs(xml)


def test_size_caps():
    with pytest.raises(CircuitJSImportError, match="too large"):
        import_circuitjs("<cir>" + " " * MAX_BYTES + "</cir>")
    with pytest.raises(CircuitJSImportError, match="too many"):
        import_circuitjs("<cir>" + '<w x="0 0 16 0" f="0"/>' * 401 + "</cir>")


def test_empty_circuit():
    r = import_circuitjs('<cir f="1" ts="0.000005" ic="10.2" cb="50" pb="50" vr="5" mts="5e-11"/>')
    assert r.circuit.components == () and r.unsupported_nodes == frozenset()


def test_noninverting_amp_matches_template(fixture_text):
    from evals.templates import TEMPLATES
    r = import_circuitjs(cjs(fixture_text, "noninverting_amp"))
    c = r.circuit
    assert len(c.hidden) == 2
    # The template models supplies as V1 (vcc to 0, +12) and V2 (0 to vee, +12). Import models
    # them as hidden sources from vp_u1 and vn_u1 to 0 with dc = ma and dc = mi. Same circuit,
    # opposite orientation for vee, so both sides drop their supply sources before comparing.
    template = TEMPLATES["noninverting"]
    supplies = {template.component("U1").pins[p] for p in ("vcc", "vee")}

    def drop(circuit, ids):
        return circuit.model_copy(update={"components": tuple(x for x in circuit.components if x.id not in ids),
                                          "hidden": ()})

    template_supplies = {x.id for x in template.components if x.kind == "vsource" and set(x.pins.values()) & supplies}
    assert netlist_match(drop(c, set(c.hidden)), drop(template, template_supplies))
    u = c.component("U1")
    assert {c.component(h).params["dc"] for h in c.hidden} == {12.0, -12.0}
    assert {u.pins["vcc"], u.pins["vee"]} == {"vp_u1", "vn_u1"}


def test_bjt_maps_type_and_beta():
    # Attribute names pn and be from the spike's captured NPN export.
    xml = ('<cir><t x="400 400 432 400" f="0" pn="1" be="150" mo="default"/>'
           '<t x="400 500 432 500" f="1" pn="-1" be="80" mo="default"/></cir>')
    c = import_circuitjs(xml).circuit
    q1, q2 = c.component("Q1"), c.component("Q2")
    assert (q1.kind, q1.params, q2.kind, q2.params) == ("npn", {"beta": 150.0}, "pnp", {"beta": 80.0})
    # Q1 is r0 unmirrored: b at (400,400), c at (432,384), e at (432,416); all separate nodes.
    assert len({q1.pins["b"], q1.pins["c"], q1.pins["e"]}) == 3
