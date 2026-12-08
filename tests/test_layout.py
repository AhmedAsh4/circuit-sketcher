"""Export reuses the drawn wires and routes new connections orthogonally without merging nodes."""
import json
from collections import Counter
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from circuit_sketcher.circuit.edits import EditOp, apply_edits
from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from evals.generators.faults import generate_faults
from tests.layout_metrics import diagonals, ground_boxes, same_nets, wire_boxes

ROOT = Path(__file__).resolve().parents[1]
_DIRS = (ROOT / "tests" / "fixtures" / "circuitjs", ROOT / "web" / "src" / "gallery")
XML_FILES = sorted(p for d in _DIRS for p in d.glob("*.xml"))
GALLERY_LED = ROOT / "web" / "src" / "gallery" / "led_no_resistor.xml"
LED_REPLAY = ROOT / "replays" / "led_no_resistor.json"
# rail_5v.xml: the importer turns the `R` rail into a source whose n end is a new ground post, and the
# export draws it as a `v` plus a ground symbol there, so its ground set grows by one (docs/rulings.md).
NOT_EXACT = {"rail_5v.xml"}


def _ids(p: Path) -> str:
    return f"{p.parent.name}/{p.name}"


def _bag(boxes) -> Counter:
    return Counter((b.x1, b.y1, b.x2, b.y2) for b in boxes)


def _touches(box, points) -> bool:
    return (box.x1, box.y1) in points or (box.x2, box.y2) in points


def _led_fixed():
    first = import_circuitjs(GALLERY_LED.read_text(encoding="utf-8")).circuit
    events = json.loads(LED_REPLAY.read_text(encoding="utf-8"))["events"]
    proposal = next(e for e in events if e["event"] == "approval")["data"]["proposal"]
    ops = TypeAdapter(list[EditOp]).validate_python(proposal["ops"])
    return first, apply_edits(first, ops)


@pytest.mark.parametrize("path", [p for p in XML_FILES if p.name not in NOT_EXACT], ids=_ids)
def test_unedited_import_reproduces_wires_and_grounds_exactly(path):
    xml = path.read_text(encoding="utf-8")
    out = export_circuitjs(import_circuitjs(xml).circuit)
    assert _bag(wire_boxes(out)) == _bag(wire_boxes(xml))
    assert _bag(ground_boxes(out)) == _bag(ground_boxes(xml))


def test_cases_were_found():
    assert len(XML_FILES) >= 15 and NOT_EXACT <= {p.name for p in XML_FILES}


@pytest.mark.parametrize("path", XML_FILES, ids=_ids)
def test_round_trip_keeps_nets(path):
    c = import_circuitjs(path.read_text(encoding="utf-8")).circuit
    assert same_nets(c, import_circuitjs(export_circuitjs(c)).circuit)


def test_led_fix_keeps_unchanged_wires_and_routes_orthogonally():
    first, fixed = _led_fixed()
    out = export_circuitjs(fixed)
    assert "R1" not in fixed.layout  # R1 is new; the old placement draws it
    back = import_circuitjs(out).circuit
    r1 = back.layout["R1"]
    r1_posts = {(r1.x1, r1.y1), (r1.x2, r1.y2)}
    # The only node whose members did not change is ground: its wires come back as drawn.
    ground_wires = [w for w in first.drawing.wires if (w.y1, w.y2) == (224, 224)]
    assert _bag(w for w in wire_boxes(out) if _touches(w, {(96, 224), (224, 224)})) == _bag(ground_wires)
    assert (96, 96, 224, 96) not in _bag(wire_boxes(out))  # it would join n1 and n2
    assert [w for w in diagonals(out) if not _touches(w, r1_posts)] == []
    assert same_nets(fixed, back)


def _rails_off_ground(c) -> bool:
    """An op-amp supply node that no source ties to ground, or a supply source that is shorted."""
    supply = {x.pins[p] for x in c.components if x.kind == "opamp" for p in ("vcc", "vee")}
    sources = [x for x in c.components if x.kind == "vsource" and set(x.pins.values()) & supply]
    return any("0" not in x.pins.values() or len(set(x.pins.values())) == 1 for x in sources) or any(
        not any(n in x.pins.values() and "0" in x.pins.values() for x in sources) for n in supply)


def test_fifty_faults_round_trip_keeps_nets():
    # Every wire here is routed, so this is the merge test. Orthogonality is not asserted: the old grid
    # placement can box a link in (Task 3 replaces it). netlist_match, not same_nets: the importer
    # renumbers ids in document order, and a fault's components are not in id order.
    for ex in generate_faults(50, seed=7):
        if any("pulse" in x.params for x in ex.circuit.components):
            continue  # pulse sources cannot be exported yet
        if _rails_off_ground(ex.circuit):
            continue  # CircuitJS op-amps have no supply pins; Plan 2's exporter cannot keep these either
        out = export_circuitjs(ex.circuit)
        assert netlist_match(import_circuitjs(out).circuit, ex.circuit), ex.id
