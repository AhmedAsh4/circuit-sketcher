"""The layout helpers measure what they claim to. Plan 3b tests lean on them."""
from circuit_sketcher.circuit.schema import Circuit
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from tests.layout_metrics import (
    diagonals,
    ground_boxes,
    overlapping_parts,
    same_nets,
    wire_boxes,
    wires_through_bodies,
)

SERIES = """<cir f="1">
  <r x="96 96 224 96" f="0" r="470"/>
  <r x="224 96 352 96" f="0" r="470"/>
  <w x="96 96 96 224" f="0"/>
  <g x="96 224 96 256" f="0"/>
</cir>"""


def test_counts_and_diagonals():
    xml = SERIES.replace("</cir>", '<w x="0 0 32 32" f="0"/></cir>')
    assert len(wire_boxes(xml)) == 2 and len(ground_boxes(xml)) == 1
    assert [(b.x1, b.y1) for b in diagonals(xml)] == [(0, 0)]


def test_parts_meeting_at_a_post_do_not_overlap():
    assert overlapping_parts(SERIES) == []


def test_parts_on_top_of_each_other_overlap():
    xml = SERIES.replace("224 96 352 96", "160 96 288 96")
    assert overlapping_parts(xml) == [("r1", "r2")]


def test_wire_through_a_body_is_found_but_a_wire_at_a_post_is_not():
    assert wires_through_bodies(SERIES) == []
    through = SERIES.replace("</cir>", '<w x="160 32 160 160" f="0"/></cir>')
    assert [(b.x1, b.y1) for b in wires_through_bodies(through)] == [(160, 32)]


def test_same_nets_ignores_node_names_but_not_membership(led_circuit):
    d = led_circuit.model_dump()
    renamed = Circuit.model_validate(
        {**d, "components": [{**c, "pins": {k: "zz" if v == "n1" else v for k, v in c["pins"].items()}}
                             for c in d["components"]]})
    assert same_nets(led_circuit, renamed)
    merged = Circuit.model_validate(
        {**d, "components": [{**c, "pins": {k: "0" if v == "n1" else v for k, v in c["pins"].items()}}
                             for c in d["components"]]})
    assert not same_nets(led_circuit, merged)


def test_ground_is_not_just_another_net():
    c = import_circuitjs(SERIES).circuit
    d = c.model_dump()
    swapped = Circuit.model_validate({**d, "components": [
        {**x, "pins": {k: ("n9" if v == "0" else v) for k, v in x["pins"].items()}} for x in d["components"]]})
    assert not same_nets(c, swapped)
