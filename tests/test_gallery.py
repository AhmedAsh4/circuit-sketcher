"""The public gallery: five harder circuits, what the check says about each, a fix that works, a replay each."""
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from circuit_sketcher.check import check_circuit
from circuit_sketcher.circuit.edits import EditOp, apply_edits
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from tests import layout_metrics

ROOT = Path(__file__).resolve().parents[1]
GALLERY_DIR = ROOT / "web" / "src" / "gallery"
REPLAYS_DIR = ROOT / "replays"

STARTERS = ("led_no_resistor", "led_ok", "opamp_floating_input", "rc_lowpass")
HARDER = ("led_overcurrent", "two_led_branches", "npn_floating_base", "noninverting_lifted_ground", "led_no_ground")

# Topology issues (code, components) the static rules give with no simulator, per new circuit.
EXPECTED_ISSUES = {
    "led_overcurrent": [],  # OVER_RATING_CURRENT needs the simulator, see SIM_ISSUES
    "two_led_branches": [("LED_NO_RESISTOR", ("D2",))],
    "npn_floating_base": [("FLOATING_NODE", ("Q1",)), ("FLOATING_NODE", ("R1",))],
    "noninverting_lifted_ground": [("FLOATING_NODE", ("R2",))],
    "led_no_ground": [("LED_NO_RESISTOR", ("D1",)), ("NO_GROUND", ())],
}
SIM_ISSUES = {"led_overcurrent": [("OVER_RATING_CURRENT", ("D1",))]}
# Needs a recorded replay: an error issue with no simulator, or one only the simulator finds.
NEEDS_REPLAY = {gid for gid, issues in EXPECTED_ISSUES.items() if issues} | set(SIM_ISSUES)

# Gallery ids with an error issue and no replay file yet, each with a one-line reason.
NO_REPLAY = {
    "led_overcurrent": "awaiting owner recording",
    "two_led_branches": "awaiting owner recording",
    "npn_floating_base": "awaiting owner recording",
    "noninverting_lifted_ground": "awaiting owner recording",
    "led_no_ground": "awaiting owner recording",
}


def _fix_ops(gid: str, c) -> list[dict]:
    """Edit ops that fix each circuit, written against the ids and nodes the importer gives it."""
    node = lambda cid, pin: c.component(cid).pins[pin]  # noqa: E731
    series = lambda cid, a, b: {"op": "add_component", "component": {  # noqa: E731
        "id": cid, "kind": "resistor", "pins": {"a": a, "b": b}, "params": {"r": 470}}}
    match gid:
        case "led_overcurrent":
            return [{"op": "set_param", "component": "R1", "param": "r", "value": 470}]
        case "two_led_branches":
            return [series("R2", node("D2", "a"), "d2_in"),
                    {"op": "reconnect_pin", "component": "D2", "pin": "a", "node": "d2_in"}]
        case "npn_floating_base":
            return [{"op": "reconnect_pin", "component": "R1", "pin": "b", "node": node("Q1", "b")}]
        case "noninverting_lifted_ground":
            return [{"op": "reconnect_pin", "component": "R2", "pin": "b", "node": "0"}]
        case "led_no_ground":
            return [{"op": "reconnect_pin", "component": "V1", "pin": "n", "node": "0"},
                    {"op": "reconnect_pin", "component": "D1", "pin": "k", "node": "0"},
                    series("R1", node("V1", "p"), "led_in"),
                    {"op": "reconnect_pin", "component": "D1", "pin": "a", "node": "led_in"}]
    raise KeyError(gid)


def _xml(gid: str) -> str:
    return (GALLERY_DIR / f"{gid}.xml").read_text(encoding="utf-8")


def _imported(gid: str):
    return import_circuitjs(_xml(gid))


def _fixed(gid: str):
    c = _imported(gid).circuit
    ops = TypeAdapter(list[EditOp]).validate_python(_fix_ops(gid, c))
    return apply_edits(c, ops)


def _pairs(result) -> list[tuple[str, tuple[str, ...]]]:
    return sorted((i.code, tuple(i.components)) for i in result.issues)


def _assert_orderly(circuit, label: str) -> None:
    xml = export_circuitjs(circuit)
    assert not layout_metrics.diagonals(xml), f"{label}: a diagonal wire"
    assert not layout_metrics.overlapping_parts(xml), f"{label}: parts overlap"
    assert not layout_metrics.wires_through_bodies(xml), f"{label}: a wire crosses a part"
    assert layout_metrics.same_nets(import_circuitjs(xml).circuit, circuit), f"{label}: nets do not round trip"


def test_the_gallery_files_are_the_starters_and_the_harder_five():
    assert sorted(p.stem for p in GALLERY_DIR.glob("*.xml")) == sorted(STARTERS + HARDER)


@pytest.mark.parametrize("gid", HARDER)
def test_topology_issues_match_the_table(gid):
    imported = _imported(gid)
    result = check_circuit(imported.circuit, imported.unsupported_nodes, sim=None)
    assert _pairs(result) == sorted(EXPECTED_ISSUES[gid])


@pytest.mark.parametrize("gid", HARDER)
def test_the_drawing_is_orderly(gid):
    xml = _xml(gid)
    assert not layout_metrics.diagonals(xml)
    assert not layout_metrics.overlapping_parts(xml)
    assert not layout_metrics.wires_through_bodies(xml)
    assert export_circuitjs(_imported(gid).circuit).count("<w ") == xml.count("<w ")


@pytest.mark.parametrize("gid", HARDER)
def test_the_tables_fix_leaves_no_error_and_an_orderly_export(gid):
    fixed = _fixed(gid)
    result = check_circuit(fixed, sim=None)
    assert not [i for i in result.issues if i.severity == "error"]
    _assert_orderly(fixed, gid)


@pytest.mark.integration
def test_the_overcurrent_led_is_found_by_the_simulator():
    imported = _imported("led_overcurrent")
    result = check_circuit(imported.circuit, imported.unsupported_nodes)
    assert result.sim_ok, result.sim_error
    assert _pairs(result) == SIM_ISSUES["led_overcurrent"]


@pytest.mark.integration
@pytest.mark.parametrize("gid", HARDER)
def test_every_harder_example_is_clean_after_its_fix_with_the_simulator(gid):
    fixed = _fixed(gid)
    result = check_circuit(fixed)
    assert result.sim_ok, result.sim_error
    assert not [i for i in result.issues if i.severity == "error"], result.issues
    _assert_orderly(fixed, gid)


def test_every_gallery_id_with_an_error_has_a_replay_or_a_reason():
    erroring = set(SIM_ISSUES)  # the simulator finds these; the static rules do not
    for gid in STARTERS + HARDER:
        imported = _imported(gid)
        result = check_circuit(imported.circuit, imported.unsupported_nodes, sim=None)
        if [i for i in result.issues if i.severity == "error"]:
            erroring.add(gid)
    assert {"led_no_resistor", "opamp_floating_input"} | NEEDS_REPLAY == erroring
    for gid in sorted(erroring):
        has_file = (REPLAYS_DIR / f"{gid}.json").exists()
        assert has_file or gid in NO_REPLAY, f"{gid}: no replay and no reason"


def test_no_replay_entries_are_real_unrecorded_gallery_ids_with_a_one_line_reason():
    for gid, reason in NO_REPLAY.items():
        assert (GALLERY_DIR / f"{gid}.xml").exists(), gid
        assert not (REPLAYS_DIR / f"{gid}.json").exists(), f"{gid} has a replay now; drop it from NO_REPLAY"
        assert reason and "\n" not in reason and chr(0x2014) not in reason


def test_the_picker_lists_every_circuit_with_its_level():
    source = (GALLERY_DIR / "index.ts").read_text(encoding="utf-8")
    levels = dict(re.findall(r"id: '(\w+)',\s*name: '[^']+',\s*level: '(\w+)'", source))
    assert levels == {**{gid: "starter" for gid in STARTERS}, **{gid: "harder" for gid in HARDER}}
