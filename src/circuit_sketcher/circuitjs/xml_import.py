"""Import CircuitJS XML exports into the circuit schema.

The XML comes from the browser and is untrusted: it is parsed only with defusedxml, and
size and element caps are checked before anything else. Live-state attributes (`vd`, `i`,
`vBE`, `vBC`, `iv`, `sr`) are never read, so the result does not change while the sim runs.
"""
import math
from collections import defaultdict
from dataclasses import dataclass
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from pydantic import ValidationError

from ..circuit.schema import Box, Circuit, Drawing
from .geometry import posts

MAX_BYTES = 200_000
MAX_ELEMENTS = 400
MAX_COORD = 1_000_000  # far past any canvas; bounds positions and flags before geometry math

# Tag and attribute names, each learned from a captured fixture in tests/fixtures/circuitjs/.
TAG_RESISTOR = "r"          # divider_dc.xml
TAG_CAPACITOR = "c"         # rc_lowpass_ac.xml
TAG_INDUCTOR = "l"          # spike doc table (no fixture yet)
TAG_SOURCE = "v"            # led_ok.xml
TAG_DIODE = "d"             # spike doc table (no fixture yet)
TAG_LED = "LED"             # led_ok.xml
TAG_SWITCH = "s"            # switch_open.xml, switch_closed.xml
TAG_RAIL = "R"              # rail_5v.xml
TAG_WIRE = "w"              # led_ok.xml
TAG_GROUND = "g"            # led_ok.xml
TAG_BJT = "t"               # spike NPN export (pn, be)
TAG_OPAMP = "a"             # noninverting_amp.xml (ma, mi)
BJT_NPN = 1                 # spike NPN export has pn="1"
ATTR_BIAS = "bias"          # dc_source_with_bias.xml
ATTR_SWITCH_POSITION = "p"  # switch_closed.xml has p="0" and passes current; switch_open.xml has p="1"
SWITCH_CLOSED_POSITION = 0  # switch_closed.xml
WAVEFORM_DC, WAVEFORM_AC = 0, 1  # led_ok.xml wf="0", rc_lowpass_ac.xml wf="1"
# Entries that are not drawn parts and have no position: scope `o`, slider `adj` and hint `h`
# (divider_extras.xml), and model definitions seen in the upstream example corpus.
NOT_DRAWN_TAGS = frozenset({"o", "adj", "h", "mm", "rlm", "ccm", "tm", "clm", "dm"})

GROUND = "0"
_DEFAULT_LED_MAX_CURRENT = 0.02
_LED_VF = 2.0
_LED_COLORS = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "white": (1, 1, 1)}
_ID_PREFIX = {"resistor": "R", "capacitor": "C", "inductor": "L", "vsource": "V", "diode": "D",
              "led": "D", "switch": "S", "npn": "Q", "pnp": "Q", "opamp": "U"}

Post = tuple[int, int]


class CircuitJSImportError(ValueError):
    """The input is not a readable CircuitJS circuit, or it is over a size cap."""


@dataclass(frozen=True)
class ImportResult:
    circuit: Circuit
    unsupported_nodes: frozenset[str]


@dataclass(frozen=True)
class _Element:
    tag: str
    x1: int
    y1: int
    x2: int
    y2: int
    flags: int
    attrs: dict[str, str]

    def num(self, name: str, default: float | None = None) -> float:
        raw = self.attrs.get(name)
        if raw is None:
            if default is None:
                raise CircuitJSImportError(f"{self.tag} at ({self.x1},{self.y1}) has no {name!r} value")
            return default
        try:
            value = float(raw)
        except ValueError:
            value = math.nan
        if not math.isfinite(value):
            raise CircuitJSImportError(f"{self.tag} at ({self.x1},{self.y1}) has a bad {name!r} value")
        return value

    @property
    def a(self) -> Post:
        return (self.x1, self.y1)

    @property
    def b(self) -> Post:
        return (self.x2, self.y2)

    @property
    def box(self) -> Box:
        return Box(x1=self.x1, y1=self.y1, x2=self.x2, y2=self.y2)


@dataclass(frozen=True)
class _Part:
    kind: str
    pins: dict[str, Post | str]  # a post, or a fixed node name such as ground
    params: dict
    box: Box
    supplies: tuple[float, float] | None = None  # op-amp (ma, mi), imported as hidden sources


def _parse(xml: str) -> Element:
    if len(xml.encode("utf-8")) > MAX_BYTES:
        raise CircuitJSImportError(f"circuit is too large (over {MAX_BYTES} bytes)")
    try:
        root = fromstring(xml)
    except (ParseError, DefusedXmlException) as err:
        raise CircuitJSImportError(f"not a CircuitJS circuit: {type(err).__name__}") from None
    if root.tag != "cir":
        raise CircuitJSImportError("not a CircuitJS circuit")
    if len(root) > MAX_ELEMENTS:
        raise CircuitJSImportError(f"circuit has too many elements (over {MAX_ELEMENTS})")
    return root


def _element(node: Element) -> _Element:
    try:
        x1, y1, x2, y2 = (int(v) for v in node.attrib.get("x", "").split())
        flags = int(node.attrib.get("f", "0"))
    except ValueError:
        raise CircuitJSImportError(f"{node.tag} has a bad position or flags") from None
    if any(abs(v) > MAX_COORD for v in (x1, y1, x2, y2, flags)):
        raise CircuitJSImportError(f"{node.tag} has a bad position or flags")
    return _Element(node.tag, x1, y1, x2, y2, flags, dict(node.attrib))


def _source_params(e: _Element) -> dict:
    amp, bias = e.num("maxv"), e.num(ATTR_BIAS, 0.0)
    waveform = int(e.num("wf", WAVEFORM_DC))
    if waveform == WAVEFORM_DC:
        return {"dc": amp + bias}
    if waveform == WAVEFORM_AC:
        return {"sine": {"offset": bias, "amp": amp, "freq": e.num("fr")}, "ac": amp}
    return {}


def _led_color(e: _Element) -> str:
    rgb = (e.num("cr", 1.0), e.num("cg", 0.0), e.num("cb", 0.0))
    return min(_LED_COLORS, key=lambda name: sum((p - q) ** 2 for p, q in zip(rgb, _LED_COLORS[name])))


def _parts(e: _Element) -> list[_Part] | None:
    """The schema parts for one element, or None when the element is not supported."""
    two_pin = {"a": e.a, "b": e.b}
    if e.tag == TAG_RESISTOR:
        return [_Part("resistor", two_pin, {"r": e.num("r")}, e.box)]
    if e.tag == TAG_CAPACITOR:
        return [_Part("capacitor", two_pin, {"c": e.num("c")}, e.box)]
    if e.tag == TAG_INDUCTOR:
        return [_Part("inductor", two_pin, {"l": e.num("l")}, e.box)]
    if e.tag == TAG_SWITCH:
        closed = int(e.num(ATTR_SWITCH_POSITION, SWITCH_CLOSED_POSITION)) == SWITCH_CLOSED_POSITION
        return [_Part("switch", two_pin, {"closed": closed}, e.box)]
    if e.tag == TAG_DIODE:
        return [_Part("diode", {"a": e.a, "k": e.b}, {}, e.box)]
    if e.tag == TAG_LED:
        params = {"vf": _LED_VF, "if_max": e.num("mbc", _DEFAULT_LED_MAX_CURRENT), "color": _led_color(e)}
        return [_Part("led", {"a": e.a, "k": e.b}, params, e.box)]
    if e.tag == TAG_SOURCE:
        params = _source_params(e)
        return [_Part("vsource", {"n": e.a, "p": e.b}, params, e.box)] if params else None
    if e.tag == TAG_RAIL:
        params = _source_params(e)
        # The box runs n to p like a `v`, so (x2, y2) is the rail's post and the export can draw
        # it as a source without putting its ground end on the rail's node.
        box = Box(x1=e.x2, y1=e.y2, x2=e.x1, y2=e.y1)
        return [_Part("vsource", {"p": e.a, "n": GROUND}, params, box)] if "dc" in params else None
    if e.tag in (TAG_BJT, TAG_OPAMP):
        try:
            pins: dict[str, Post | str] = dict(posts(e.tag, e.x1, e.y1, e.x2, e.y2, e.flags))
        except ValueError as err:
            raise CircuitJSImportError(f"{e.tag} at ({e.x1},{e.y1}): {err}") from None
        if e.tag == TAG_BJT:
            kind = "npn" if int(e.num("pn")) == BJT_NPN else "pnp"
            return [_Part(kind, pins, {"beta": e.num("be")}, e.box)]
        return [_Part("opamp", pins, {}, e.box, supplies=(e.num("ma"), e.num("mi")))]
    return None


class _Groups:
    """Union-find over posts."""

    def __init__(self) -> None:
        self._parent: dict[Post, Post] = {}

    def find(self, p: Post) -> Post:
        self._parent.setdefault(p, p)
        while self._parent[p] != p:
            self._parent[p] = self._parent[self._parent[p]]
            p = self._parent[p]
        return p

    def union(self, a: Post, b: Post) -> None:
        self._parent[self.find(a)] = self.find(b)


def _node_names(groups: _Groups, posts: set[Post], ground_posts: set[Post]) -> dict[Post, str]:
    """Group root to node name: "0" for the ground group, then n1, n2 by smallest (y, x) post."""
    ground_roots = {groups.find(p) for p in ground_posts}
    members: dict[Post, list[Post]] = defaultdict(list)
    for p in posts:
        members[groups.find(p)].append(p)
    names = {root: GROUND for root in members if root in ground_roots}
    others = sorted((min((y, x) for x, y in group), root) for root, group in members.items() if root not in names)
    names.update({root: f"n{k}" for k, (_, root) in enumerate(others, start=1)})
    return names


def import_circuitjs(xml: str) -> ImportResult:
    """Parse CircuitJS XML into a Circuit. Raises CircuitJSImportError for bad or oversized input."""
    elements = [_element(node) for node in _parse(xml) if node.tag not in NOT_DRAWN_TAGS]
    groups = _Groups()
    ground_posts: set[Post] = set()
    wire_boxes: list[Box] = []
    ground_boxes: list[Box] = []
    parts: list[_Part] = []
    unsupported: list[tuple[str, tuple[Post, Post]]] = []
    for e in elements:
        if e.tag == TAG_WIRE:
            groups.union(e.a, e.b)
            wire_boxes.append(e.box)
        elif e.tag == TAG_GROUND:
            ground_posts.add(e.a)
            ground_boxes.append(e.box)
        elif (found := _parts(e)) is not None:
            parts.extend(found)
        else:
            unsupported.append((f"{e.tag} at ({e.x1},{e.y1})", (e.a, e.b)))

    pin_posts = {p for part in parts for p in part.pins.values() if isinstance(p, tuple)}
    odd_posts = {p for _, posts in unsupported for p in posts}
    names = _node_names(groups, pin_posts | odd_posts | ground_posts, ground_posts)

    def node(target: Post | str) -> str:
        return target if isinstance(target, str) else names[groups.find(target)]

    counters: dict[str, int] = defaultdict(int)

    def next_id(kind: str) -> str:
        prefix = _ID_PREFIX[kind]
        counters[prefix] += 1
        return f"{prefix}{counters[prefix]}"

    components, layout, hidden = [], {}, []
    for part in parts:
        cid = next_id(part.kind)
        pins = {k: node(v) for k, v in part.pins.items()}
        if part.supplies is not None:
            # CircuitJS op-amps have internal rails, not supply pins: model them as two hidden sources.
            suffix = cid.lower()
            # The negative one points from ground to vn with dc = -mi, the same orientation a
            # hand-built split supply uses, so the two compare equal.
            pins.update(vcc=f"vp_{suffix}", vee=f"vn_{suffix}")
            ma, mi = part.supplies
            for p, n, volts in ((pins["vcc"], GROUND, ma), (GROUND, pins["vee"], -mi)):
                sid = next_id("vsource")
                components.append({"id": sid, "kind": "vsource", "pins": {"p": p, "n": n}, "params": {"dc": volts}})
                hidden.append(sid)
        components.append({"id": cid, "kind": part.kind, "pins": pins, "params": part.params})
        layout[cid] = part.box
    try:
        circuit = Circuit(schema_version=1, components=components, layout=layout, hidden=hidden,
                          drawing=Drawing(wires=wire_boxes, grounds=ground_boxes),
                          unsupported=[label for label, _ in unsupported])
    except ValidationError as err:
        raise CircuitJSImportError(f"circuit has a value this tool cannot use: {err.errors()[0]['msg']}") from None
    return ImportResult(circuit, frozenset(node(p) for p in odd_posts))
