"""Export reuses the drawn wires and routes new connections orthogonally without merging nodes."""
import json
import time
from collections import Counter
from pathlib import Path

import pytest
from defusedxml.ElementTree import fromstring
from pydantic import TypeAdapter

from circuit_sketcher.circuit.edits import EditOp, apply_edits
from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from evals.generators.faults import generate_faults
from evals.templates import TEMPLATES
from tests.layout_metrics import (
    diagonals, ground_boxes, overlapping_parts, same_nets, wire_boxes, wires_through_bodies,
)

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
    assert "R1" not in fixed.layout  # R1 is new; place() draws it
    back = import_circuitjs(out).circuit
    r1 = back.layout["R1"]
    r1_posts = {(r1.x1, r1.y1), (r1.x2, r1.y2)}
    # The only node whose members did not change is ground: its ground symbols come back as drawn.
    assert first.drawing.grounds and _bag(ground_boxes(out)) == _bag(first.drawing.grounds)
    assert (96, 96, 224, 96) not in _bag(wire_boxes(out))  # it would join n1 and n2
    assert [w for w in diagonals(out) if not _touches(w, r1_posts)] == []
    assert same_nets(fixed, back)

    # A drawing with an explicit ground wire keeps that ground wire verbatim after fixing the top wire.
    fixture_led = ROOT / "tests" / "fixtures" / "circuitjs" / "led_no_resistor.xml"
    with_wire = import_circuitjs(fixture_led.read_text(encoding="utf-8")).circuit
    events = json.loads(LED_REPLAY.read_text(encoding="utf-8"))["events"]
    ops = TypeAdapter(list[EditOp]).validate_python(next(e for e in events if e["event"] == "approval")["data"]["proposal"]["ops"])
    fixed_wire_out = export_circuitjs(apply_edits(with_wire, ops))
    ground_wires = [w for w in with_wire.drawing.wires if (w.y1, w.y2) == (224, 224)]
    assert len(ground_wires) == 1
    assert _bag(w for w in wire_boxes(fixed_wire_out) if _touches(w, {(96, 224), (224, 224)})) == _bag(ground_wires)


def _rails_off_ground(c) -> bool:
    """An op-amp supply node that no source ties to ground, or a supply source that is shorted."""
    supply = {x.pins[p] for x in c.components if x.kind == "opamp" for p in ("vcc", "vee")}
    sources = [x for x in c.components if x.kind == "vsource" and set(x.pins.values()) & supply]
    return any("0" not in x.pins.values() or len(set(x.pins.values())) == 1 for x in sources) or any(
        not any(n in x.pins.values() and "0" in x.pins.values() for x in sources) for n in supply)


_BBOX_MAX = (1024, 768)
_EXPORT_BUDGET_S = 0.2


def _corpus():
    """The 50 generated faults and the clean templates, none with a layout. Returns (cases, skipped)."""
    cases, skipped = [], 0
    for ex in generate_faults(50, seed=7):
        if any("pulse" in x.params for x in ex.circuit.components) or _rails_off_ground(ex.circuit):
            skipped += 1  # CircuitJS op-amps have no supply pins; Plan 2's exporter cannot keep these either
            continue
        cases.append((ex.id, ex.circuit))
    cases += [(f"template:{name}", c) for name, c in TEMPLATES.items()]
    return cases, skipped


def _extent(xml: str) -> tuple[int, int]:
    xs, ys = [], []
    for node in fromstring(xml):
        if "x" in node.attrib:
            x1, y1, x2, y2 = (int(v) for v in node.attrib["x"].split())
            xs += [x1, x2]
            ys += [y1, y2]
    return max(xs) - min(xs), max(ys) - min(ys)


def _export_seconds(c) -> float:
    best = float("inf")
    for _ in range(3):  # min of 3 runs, so a noisy machine does not fail the bound
        start = time.perf_counter()
        export_circuitjs(c)
        best = min(best, time.perf_counter() - start)
    return best


def test_corpus_skips_exactly_the_four_supply_faults():
    assert _corpus()[1] == 4


@pytest.mark.parametrize("case", _corpus()[0], ids=lambda case: case[0])
def test_corpus_places_and_routes_cleanly(case):
    # netlist_match, not same_nets: the importer renumbers ids in document order, and a fault's
    # components are not in id order.
    name, c = case
    out = export_circuitjs(c)
    assert netlist_match(import_circuitjs(out).circuit, c), name
    assert diagonals(out) == []
    assert wires_through_bodies(out) == []  # an aligned fallback is straight, so diagonals alone misses it
    assert overlapping_parts(out) == []
    width, height = _extent(out)
    assert width <= _BBOX_MAX[0] and height <= _BBOX_MAX[1]
    assert _export_seconds(c) < _EXPORT_BUDGET_S
