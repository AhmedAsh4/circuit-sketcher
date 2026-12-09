"""Agent-added parts land beside their neighbours, and a part whose reconnected pin sits on another node moves."""
import json
from pathlib import Path

from defusedxml.ElementTree import fromstring
from pydantic import TypeAdapter

from circuit_sketcher.circuit.edits import AddComponent, EditOp, ReconnectPin, apply_edits
from circuit_sketcher.circuit.schema import Component
from circuit_sketcher.circuitjs import route
from circuit_sketcher.circuitjs.place import place
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from evals.templates import TEMPLATES
from tests.layout_metrics import (
    diagonals, ground_boxes, overlapping_parts, same_nets, wire_boxes, wires_through_bodies,
)

ROOT = Path(__file__).resolve().parents[1]
GALLERY = ROOT / "web" / "src" / "gallery"


def _fixed(name: str):
    first = import_circuitjs((GALLERY / f"{name}.xml").read_text(encoding="utf-8")).circuit
    events = json.loads((ROOT / "replays" / f"{name}.json").read_text(encoding="utf-8"))["events"]
    proposal = next(e for e in events if e["event"] == "approval")["data"]["proposal"]
    return first, apply_edits(first, TypeAdapter(list[EditOp]).validate_python(proposal["ops"]))


def _seg(b):
    return (b.x1, b.y1), (b.x2, b.y2)


def _crosses(s, t) -> bool:
    """Two axis-aligned segments cross at a point inside both (not at an end of either)."""
    (a, b), (c, d) = s, t
    if (a[1] == b[1]) == (c[1] == d[1]):
        return False
    h, v = (s, t) if a[1] == b[1] else (t, s)
    (hx1, hy), (hx2, _) = h
    (vx, vy1), (_, vy2) = v
    return min(hx1, hx2) < vx < max(hx1, hx2) and min(vy1, vy2) < hy < max(vy1, vy2)


def _new_wire_crossings(first, out: str) -> int:
    old = [_seg(b) for b in first.drawing.wires]
    new = [_seg(b) for b in wire_boxes(out) if _seg(b) not in old]
    return sum(_crosses(s, t) for s in new for t in old)


def _clean(first, fixed, out: str):
    assert diagonals(out) == []
    assert overlapping_parts(out) == []
    assert wires_through_bodies(out) == []
    assert _new_wire_crossings(first, out) <= 1
    assert same_nets(fixed, import_circuitjs(out).circuit)


def test_led_fix_puts_r1_where_the_dropped_wire_was():
    first, fixed = _fixed("led_no_resistor")
    out = export_circuitjs(fixed)
    _clean(first, fixed, out)
    r1 = import_circuitjs(out).circuit.layout["R1"]
    assert {(r1.x1, r1.y1), (r1.x2, r1.y2)} == {(96, 96), (224, 96)}


def test_opamp_fix_puts_the_feedback_resistor_by_the_inverting_input():
    first, fixed = _fixed("opamp_floating_input")
    out = export_circuitjs(fixed)
    _clean(first, fixed, out)
    back = import_circuitjs(out).circuit
    old = first.layout["R1"]
    new = [b for i, b in back.layout.items() if i.startswith("R") and b != old]
    assert len(new) == 1
    u1 = first.layout["U1"]
    inn = (u1.x1, u1.y1 - 16)  # horizontal op-amp, flags 0: inn is 16 px above the input end
    posts = [(new[0].x1, new[0].y1), (new[0].x2, new[0].y2)]
    assert min(abs(x - inn[0]) + abs(y - inn[1]) for x, y in posts) <= 128
    assert max(new[0].y1, new[0].y2) <= u1.y1 - 64


SHARED_POST = """<cir f="1" ts="0.000005" ic="10.2" cb="50" pb="50" vr="5" mts="5e-11">
  <v x="96 224 96 96" f="0" wf="0" maxv="9" />
  <LED x="96 96 224 96" f="2" mo="default-led" cr="1" cg="0" cb="0" mbc="0.02" />
  <g x="96 224 96 256" f="0" />
  <g x="224 96 224 128" f="0" />
</cir>"""


def test_reconnected_pin_on_a_shared_post_re_places_its_part():
    c = import_circuitjs(SHARED_POST).circuit
    v1 = next(x for x in c.components if x.kind == "vsource")
    d1 = next(x for x in c.components if x.kind == "led")
    vcc = v1.pins["p"]
    assert d1.pins["a"] == vcc  # the two posts share a point, so one node
    r1 = Component(id="R1", kind="resistor", pins={"a": vcc, "b": "nled"}, params={"r": 360.0})
    fixed = apply_edits(c, [AddComponent(component=r1), ReconnectPin(component=d1.id, pin="a", node="nled")])
    boxes = place(fixed, list(fixed.components))
    assert boxes[v1.id] == c.layout[v1.id]
    assert boxes[d1.id] != c.layout[d1.id]
    out = export_circuitjs(fixed)
    assert diagonals(out) == [] and overlapping_parts(out) == []
    assert same_nets(fixed, import_circuitjs(out).circuit)


def _cramped_parallel_pairs(xml: str, min_gap: int = 48) -> list[tuple[str, str]]:
    """Pairs of parallel two-pin parts with overlapping axial span and gap < `min_gap`."""
    parts = []
    for node in fromstring(xml):
        if node.tag in ("w", "g", "a", "t") or "x" not in node.attrib:
            continue
        x1, y1, x2, y2 = (int(v) for v in node.attrib["x"].split())
        parts.append((node.tag, x1, y1, x2, y2))
    bad = []
    for i, (t1, x1, y1, x2, y2) in enumerate(parts):
        for t2, a1, b1, a2, b2 in parts[i + 1 :]:
            if x1 == x2 and a1 == a2 and abs(x1 - a1) < min_gap:
                if max(min(y1, y2), min(b1, b2)) < min(max(y1, y2), max(b1, b2)):
                    bad.append((t1, t2))
            if y1 == y2 and b1 == b2 and abs(y1 - b1) < min_gap:
                if max(min(x1, x2), min(a1, a2)) < min(max(x1, x2), max(a1, a2)):
                    bad.append((t1, t2))
    return bad


def _non_downward_grounds(xml: str):
    return [b for b in ground_boxes(xml) if not (b.x1 == b.x2 and b.y2 > b.y1)]


SOLO_LED = (
    '<cir f="1" ts="0.000005" ic="10.2" cb="50" pb="50" vr="5" mts="5e-11">'
    '<LED x="224 96 224 224" f="2" mo="default-led" cr="1" cg="0" cb="0" mbc="0.02" /></cir>'
)


def test_solo_led_fix_places_upright_source_and_spaced_resistor_with_downward_grounds():
    first = import_circuitjs(SOLO_LED).circuit
    fixed = apply_edits(
        first,
        [
            AddComponent(component=Component(id="V1", kind="vsource", pins={"n": "0", "p": "n1"}, params={"dc": 5.0})),
            AddComponent(component=Component(id="R1", kind="resistor", pins={"a": "0", "b": "n2"}, params={"r": 330.0})),
        ],
    )
    out = export_circuitjs(fixed)
    _clean(first, fixed, out)
    v1 = import_circuitjs(out).circuit.layout["V1"]
    assert v1.x1 == v1.x2 and v1.y1 > v1.y2
    assert _cramped_parallel_pairs(out) == []
    assert _non_downward_grounds(out) == []


def test_two_led_branches_fix_bridges_the_96px_gap_cleanly():
    first, fixed = _fixed("two_led_branches")
    out = export_circuitjs(fixed)
    _clean(first, fixed, out)
    back = import_circuitjs(out).circuit
    r2 = back.layout["R2"]
    assert {(r2.x1, r2.y1), (r2.x2, r2.y2)} == {(96, 96), (192, 96)}
    r2_seg = ((r2.x1, r2.y1), (r2.x2, r2.y2))
    assert not any(route.wire_runs_beside_body(((w.x1, w.y1), (w.x2, w.y2)), r2_seg) for w in wire_boxes(out))


def test_fresh_templates_draw_left_to_right_without_crowding():
    for name in ("led_driver", "divider", "rc_lowpass", "rc_highpass"):
        out = export_circuitjs(TEMPLATES[name])
        assert diagonals(out) == []
        assert overlapping_parts(out) == []
        assert wires_through_bodies(out) == []
        assert _cramped_parallel_pairs(out) == [], name
        assert _non_downward_grounds(out) == [], name
        back = import_circuitjs(out).circuit
        v1 = back.layout["V1"]
        assert v1.x1 == v1.x2 and v1.y1 > v1.y2
        assert min(min(b.x1, b.x2) for k, b in back.layout.items() if k != "V1") >= v1.x1
