"""Geometry helpers for layout tests: read a CircuitJS XML and report what the drawing looks like."""
from collections import defaultdict
from itertools import combinations

from defusedxml.ElementTree import fromstring

from circuit_sketcher.circuit.schema import Box, Circuit
from circuit_sketcher.circuitjs.geometry import posts
from circuit_sketcher.circuitjs.xml_import import GROUND, TAG_GROUND, TAG_WIRE

POST_CLEARANCE = 8  # a part body is shrunk by this much at each post end
_BODY_HALF_WIDTH = 8  # a two-pin body is drawn this far to each side of its axis
_NOT_PARTS = frozenset({TAG_WIRE, TAG_GROUND, "o", "adj", "h", "mm", "rlm", "ccm", "tm", "clm", "dm"})


def _elements(xml: str):
    for node in fromstring(xml):
        try:
            x1, y1, x2, y2 = (int(v) for v in node.attrib["x"].split())
        except (KeyError, ValueError):
            continue
        yield node.tag, node.attrib, Box(x1=x1, y1=y1, x2=x2, y2=y2)


def _boxes(xml: str, tag: str) -> list[Box]:
    return [box for t, _, box in _elements(xml) if t == tag]


def wire_boxes(xml: str) -> list[Box]:
    return _boxes(xml, TAG_WIRE)


def ground_boxes(xml: str) -> list[Box]:
    return _boxes(xml, TAG_GROUND)


def diagonals(xml: str) -> list[Box]:
    """Wires that are neither horizontal nor vertical."""
    return [b for b in wire_boxes(xml) if b.x1 != b.x2 and b.y1 != b.y2]


def _body(tag: str, attrs, box: Box) -> tuple[float, float, float, float] | None:
    """The interior rectangle (x_lo, y_lo, x_hi, y_hi) of a part, or None when it has no interior."""
    if tag in ("t", "a"):
        flags = int(attrs.get("f", "0"))
        try:
            p = posts(tag, box.x1, box.y1, box.x2, box.y2, flags)
        except ValueError:
            return None
        xs = [x for x, _ in p.values()]
        ys = [y for _, y in p.values()]
        lo_x, hi_x, lo_y, hi_y = min(xs), max(xs), min(ys), max(ys)
    else:
        lo_x, hi_x = sorted((box.x1, box.x2))
        lo_y, hi_y = sorted((box.y1, box.y2))
        half = _BODY_HALF_WIDTH
    if lo_y == hi_y and tag not in ("t", "a"):
        return lo_x + POST_CLEARANCE, lo_y - half, hi_x - POST_CLEARANCE, hi_y + half
    if lo_x == hi_x and tag not in ("t", "a"):
        return lo_x - half, lo_y + POST_CLEARANCE, hi_x + half, hi_y - POST_CLEARANCE
    return lo_x + POST_CLEARANCE, lo_y + POST_CLEARANCE, hi_x - POST_CLEARANCE, hi_y - POST_CLEARANCE


def _part_bodies(xml: str) -> list[tuple[str, tuple[float, float, float, float]]]:
    counters: dict[str, int] = defaultdict(int)
    out = []
    for tag, attrs, box in _elements(xml):
        if tag in _NOT_PARTS:
            continue
        counters[tag] += 1
        body = _body(tag, attrs, box)
        if body is not None and body[0] < body[2] and body[1] < body[3]:
            out.append((f"{tag}{counters[tag]}", body))
    return out


def _interiors_meet(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def overlapping_parts(xml: str) -> list[tuple[str, str]]:
    """Pairs of part bodies whose interiors intersect. Parts sharing a post never count.

    Parts are named by tag and a per-tag counter in document order ("r1", "a1"), not by component id.
    """
    bodies = _part_bodies(xml)
    return [(n1, n2) for (n1, b1), (n2, b2) in combinations(bodies, 2) if _interiors_meet(b1, b2)]


def wires_through_bodies(xml: str) -> list[Box]:
    """Wires that cross the interior of a part body."""
    bodies = [b for _, b in _part_bodies(xml)]
    found = []
    for w in wire_boxes(xml):
        rect = (min(w.x1, w.x2), min(w.y1, w.y2), max(w.x1, w.x2), max(w.y1, w.y2))
        if any(_segment_hits(rect, b) for b in bodies):
            found.append(w)
    return found


def _segment_hits(seg, body) -> bool:
    """True when an axis-aligned segment passes through the open interior of `body`."""
    sx1, sy1, sx2, sy2 = seg
    if sy1 == sy2:
        return body[1] < sy1 < body[3] and sx1 < body[2] and body[0] < sx2
    if sx1 == sx2:
        return body[0] < sx1 < body[2] and sy1 < body[3] and body[1] < sy2
    return _interiors_meet((sx1, sy1, sx2, sy2), body)


def _net_sets(c: Circuit) -> set[frozenset[tuple[str, str]]]:
    nodes: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for comp in c.components:
        for pin, node in comp.pins.items():
            nodes[node].add((comp.id, pin))
    # The ground node carries a marker, so a net that merely has the same pins as ground is not ground.
    return {frozenset(members | ({("", GROUND)} if name == GROUND else set())) for name, members in nodes.items()}


def same_nets(a: Circuit, b: Circuit) -> bool:
    """Equal as sets of per-node (id, pin) sets. Ground stays ground; other names may differ."""
    return _net_sets(a) == _net_sets(b)
