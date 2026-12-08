"""Export a Circuit as CircuitJS XML.

Parts with a layout box keep it; new parts, and parts a reconnected pin displaced, are placed beside
their neighbours (`place.place`). Drawn wires and ground symbols that still fit the circuit are kept
as they are (`route.kept`); the rest of each node is joined by horizontal and vertical wires, and
each ground group without a symbol gets one. Hidden components and `unsupported` entries are not drawn. A source that only powers op-amp supply pins is folded
into the op-amp's `ma` / `mi` rails instead of being drawn, since CircuitJS op-amps have no
supply pins.
"""
from collections import defaultdict
from xml.etree.ElementTree import Element, SubElement, indent, tostring

from ..circuit.schema import Box, Circuit, Component
from . import route
from .place import MULTI_PIN, TWO_PIN, pin_posts, place
from .xml_import import (
    ATTR_BIAS, ATTR_SWITCH_POSITION, BJT_NPN, GROUND, SWITCH_CLOSED_POSITION, TAG_GROUND, TAG_WIRE, WAVEFORM_AC,
    WAVEFORM_DC,
)

HEADER = {"f": "1", "ts": "0.000005", "ic": "10.2", "cb": "50", "pb": "50", "vr": "5", "mts": "5e-11"}

Post = tuple[int, int]

_OPAMP_SUPPLY_PINS = ("vcc", "vee")

_AC_DEFAULT_FREQ = 1000.0
_OPAMP_DEFAULT_RAILS = (15.0, -15.0)
_DEFAULT_BETA = 100.0
_LED_FLAGS = "2"  # every LED in the captured fixtures (led_ok.xml) has f="2"
_LED_RGB = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "white": (1, 1, 1)}


def _num(v: float) -> str:
    return format(float(v), ".12g")


def _xy(box: Box) -> str:
    return f"{box.x1} {box.y1} {box.x2} {box.y2}"


def _supply_only(c: Circuit) -> set[str]:
    """Visible sources from ground to a node that only op-amp supply pins use."""
    users: dict[str, list[tuple[Component, str]]] = defaultdict(list)
    for comp in c.components:
        for pin, node in comp.pins.items():
            users[node].append((comp, pin))
    found = set()
    for comp in c.components:
        if comp.kind != "vsource" or GROUND not in comp.pins.values():
            continue
        others = [n for n in comp.pins.values() if n != GROUND]
        if len(others) != 1:
            continue
        rest = [(x, pin) for x, pin in users[others[0]] if x.id != comp.id]
        if rest and all(x.kind == "opamp" and pin in _OPAMP_SUPPLY_PINS for x, pin in rest):
            found.add(comp.id)
    return found


def _rail_volts(c: Circuit, node: str, default: float) -> float:
    """DC voltage a source holds `node` at relative to ground, or `default` when none does."""
    for comp in c.components:
        if comp.kind == "vsource" and "dc" in comp.params and set(comp.pins.values()) == {node, GROUND}:
            return comp.params["dc"] if comp.pins["p"] == node else -comp.params["dc"]
    return default


def _source_attrs(comp: Component) -> dict[str, str]:
    q = comp.params
    if "pulse" in q:
        raise ValueError(f"{comp.id}: pulse sources cannot be exported to CircuitJS yet")
    if "sine" in q:
        s = q["sine"]
        attrs = {"wf": str(WAVEFORM_AC), "fr": _num(s["freq"]), "maxv": _num(s["amp"])}
        bias = s["offset"]
    elif "ac" in q:
        attrs = {"wf": str(WAVEFORM_AC), "fr": _num(_AC_DEFAULT_FREQ), "maxv": _num(q["ac"])}
        bias = q.get("dc", 0.0)
    else:
        attrs, bias = {"wf": str(WAVEFORM_DC), "maxv": _num(q["dc"])}, 0.0
    if bias:
        attrs[ATTR_BIAS] = _num(bias)
    return attrs


def _attrs(c: Circuit, comp: Component) -> tuple[dict[str, str], str]:
    """Element attributes beyond `x`, and the flags."""
    q = comp.params
    match comp.kind:
        case "resistor" | "capacitor" | "inductor":
            key = {"resistor": "r", "capacitor": "c", "inductor": "l"}[comp.kind]
            return {key: _num(q[key])}, "0"
        case "switch":
            position = SWITCH_CLOSED_POSITION if q.get("closed") else 1 - SWITCH_CLOSED_POSITION
            return {ATTR_SWITCH_POSITION: str(position)}, "0"
        case "vsource":
            return _source_attrs(comp), "0"
        case "diode":
            return {"mo": "default"}, "0"
        case "led":
            r, g, b = _LED_RGB.get(q.get("color", "red"), _LED_RGB["red"])
            return {"mo": "default-led", "cr": str(r), "cg": str(g), "cb": str(b), "mbc": _num(q["if_max"])}, _LED_FLAGS
        case "npn" | "pnp":
            pn = BJT_NPN if comp.kind == "npn" else -BJT_NPN
            return {"pn": str(pn), "be": _num(q.get("beta", _DEFAULT_BETA)), "mo": "default"}, "0"
        case "opamp":
            ma = _rail_volts(c, comp.pins["vcc"], _OPAMP_DEFAULT_RAILS[0])
            mi = _rail_volts(c, comp.pins["vee"], _OPAMP_DEFAULT_RAILS[1])
            return {"ma": _num(ma), "mi": _num(mi), "ga": "100000"}, "0"
    raise ValueError(f"{comp.id}: a {comp.kind} cannot be exported to CircuitJS")


def export_circuitjs(c: Circuit) -> str:
    """CircuitJS XML for `c`. Raises ValueError for parts it cannot draw or a layout that merges nodes."""
    skip = set(c.hidden) | _supply_only(c)
    drawn = [x for x in c.components if x.id not in skip]
    for x in drawn:
        if x.kind not in TWO_PIN and x.kind not in MULTI_PIN:
            raise ValueError(f"{x.id}: a {x.kind} cannot be exported to CircuitJS")
    boxes = place(c, drawn)
    keep = [x for x in drawn if c.layout.get(x.id) == boxes[x.id]]
    wires, grounds = route.kept(c.drawing, _post_nodes(c, keep, boxes))
    post_node = _post_nodes(c, drawn, boxes)
    route.check_grounds(grounds, post_node)
    nets = route.wire_nets(wires, post_node)
    bodies = [tuple(pin_posts(x, boxes[x.id]).values()) for x in drawn]
    blocked, new_wires = route.connect_all(post_node, nets, bodies, [((g.x1, g.y1), (g.x2, g.y2)) for g in grounds])
    new_grounds = route.new_grounds(post_node, nets, grounds, blocked)

    root = Element("cir", HEADER)
    for x in drawn:
        tag = TWO_PIN[x.kind][0] if x.kind in TWO_PIN else MULTI_PIN[x.kind][0]
        attrs, flags = _attrs(c, x)
        SubElement(root, tag, {"x": _xy(boxes[x.id]), "f": flags, **attrs})
    for box in (*wires, *new_wires):
        SubElement(root, TAG_WIRE, {"x": _xy(box), "f": "0"})
    for box in (*grounds, *new_grounds):
        SubElement(root, TAG_GROUND, {"x": _xy(box), "f": "0"})
    indent(root)
    return tostring(root, encoding="unicode")


def _post_nodes(c: Circuit, parts: list[Component], boxes: dict[str, Box]) -> dict[Post, str]:
    """Post to node for `parts`. Raises ValueError when two nodes share a post."""
    owner: dict[Post, str] = {}
    for x in parts:
        for pin, post in pin_posts(x, boxes[x.id]).items():
            node = x.pins[pin]
            if owner.setdefault(post, node) != node:
                raise ValueError(f"layout puts nodes {owner[post]} and {node} on the same point {post}")
    return owner
