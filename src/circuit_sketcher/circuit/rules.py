"""Rule checks: nine issue codes. Pure functions of a circuit and an optional operating point.

Components listed in `Circuit.hidden` are never named in SHORT_SOURCE or FLOATING_NODE issues.
"""
from collections import defaultdict

from .schema import Circuit, Issue

GROUND = "0"
_OPAMP_INPUTS = {"inp": "non-inverting", "inn": "inverting"}


class _Groups:
    """Minimal union-find over node names."""

    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self._parent.setdefault(x, x)
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        self._parent[self.find(a)] = self.find(b)


def _coords(c: Circuit, component_ids) -> tuple[tuple[int, int], ...]:
    boxes = (c.layout[i] for i in component_ids if i in c.layout)
    return tuple(((b.x1 + b.x2) // 2, (b.y1 + b.y2) // 2) for b in boxes)


def _issue(c: Circuit, code: str, message: str, components=(), nodes=(), severity: str = "error") -> Issue:
    components = tuple(components)
    return Issue(code=code, severity=severity, components=components, nodes=tuple(nodes),
                 message=message, coords=_coords(c, components))


def _no_ground(c: Circuit, on_node) -> list[Issue]:
    if not c.components or GROUND in on_node:
        return []
    return [_issue(c, "NO_GROUND", "The circuit has no ground. Connect one part to node 0.")]


def _opamp_inputs(c: Circuit, on_node) -> list[Issue]:
    found = []
    for comp in c.components:
        if comp.kind != "opamp":
            continue
        for pin, label in _OPAMP_INPUTS.items():
            node = comp.pins[pin]
            if len(on_node[node]) == 1:
                found.append(_issue(c, "OPAMP_INPUT_FLOATING",
                                    f"The {label} input of {comp.id} is not connected to anything.", (comp.id,), (node,)))
    return found


def _floating_nodes(c: Circuit, on_node, skip: set[str]) -> list[Issue]:
    groups = _Groups()
    for comp in c.components:
        nodes = list(comp.pins.values())
        for other in nodes[1:]:
            groups.union(nodes[0], other)
    has_ground = GROUND in on_node
    found = []
    for node in sorted(on_node):
        if node == GROUND or node in skip:
            continue
        attached = on_node[node]
        if all(comp.id in c.hidden for comp, _ in attached):
            continue
        if len(attached) == 1:
            comp, pin = attached[0]
            found.append(_issue(c, "FLOATING_NODE", f"Pin {pin} of {comp.id} is not connected to anything.", (comp.id,), (node,)))
        elif has_ground and groups.find(node) != groups.find(GROUND):
            ids = sorted({comp.id for comp, _ in attached if comp.id not in c.hidden})
            found.append(_issue(c, "FLOATING_NODE", f"Node {node} is not connected to ground, so its voltage is undefined.", ids, (node,)))
    return found


def _short_sources(c: Circuit) -> list[Issue]:
    groups = _Groups()
    for comp in c.components:
        if comp.kind == "inductor" or (comp.kind == "switch" and comp.params.get("closed") is True):
            groups.union(comp.pins["a"], comp.pins["b"])
    found = []
    for comp in c.components:
        if comp.kind != "vsource" or comp.id in c.hidden:
            continue
        p, n = comp.pins["p"], comp.pins["n"]
        if groups.find(p) == groups.find(n):
            found.append(_issue(c, "SHORT_SOURCE",
                                f"{comp.id} is short-circuited: its two terminals are joined by nothing but wires, inductors or closed switches.",
                                (comp.id,), sorted({p, n})))
    return found


def _led_no_resistor(c: Circuit) -> list[Issue]:
    sources: dict[frozenset[str], str] = {}
    for comp in c.components:
        ends = frozenset((comp.pins["p"], comp.pins["n"])) if comp.kind == "vsource" else frozenset()
        if len(ends) == 2:
            sources.setdefault(ends, comp.id)
    found = []
    for comp in c.components:
        if comp.kind != "led":
            continue
        ends = frozenset((comp.pins["a"], comp.pins["k"]))
        if ends in sources:
            found.append(_issue(c, "LED_NO_RESISTOR",
                                f"{comp.id} is driven straight from {sources[ends]} with no current-limiting resistor.",
                                (comp.id,), sorted(ends)))
    return found


def _rating_issues(c: Circuit, op: dict[str, float] | None) -> list[Issue]:
    if op is None:
        return []

    def volts(node: str) -> float | None:
        return 0.0 if node == GROUND else op.get(f"v({node})")

    found = []
    for comp in c.components:
        rating = comp.rating
        if comp.kind == "resistor" and rating and rating.power_w:
            va, vb = volts(comp.pins["a"]), volts(comp.pins["b"])
            if va is not None and vb is not None:
                watts = (va - vb) ** 2 / comp.params["r"]
                if watts > rating.power_w:
                    found.append(_issue(c, "OVER_RATING_POWER", f"{comp.id} dissipates {watts:.3g} W but is rated for {rating.power_w:.3g} W.",
                                        (comp.id,), sorted(comp.pins.values())))
        elif comp.kind == "led":
            amps = op.get(f"@d_{comp.id.lower()}[id]")
            if amps is not None and abs(amps) > comp.params["if_max"]:
                found.append(_issue(c, "OVER_RATING_CURRENT", f"{comp.id} carries {abs(amps):.3g} A but its maximum is {comp.params['if_max']:.3g} A.",
                                    (comp.id,), sorted(comp.pins.values())))
        elif comp.kind == "capacitor" and rating and rating.voltage_v:
            va, vb = volts(comp.pins["a"]), volts(comp.pins["b"])
            if va is not None and vb is not None and abs(va - vb) > rating.voltage_v:
                found.append(_issue(c, "OVER_RATING_VOLTAGE", f"{comp.id} sees {abs(va - vb):.3g} V but is rated for {rating.voltage_v:.3g} V.",
                                    (comp.id,), sorted(comp.pins.values())))
    return found


def _unsupported(c: Circuit) -> list[Issue]:
    return [_issue(c, "UNSUPPORTED_PART", f"{name} is not checked because this tool cannot model it.", severity="warning")
            for name in c.unsupported]


def check_rules(c: Circuit, op: dict[str, float] | None = None) -> list[Issue]:
    """All rule problems in `c`, sorted by (code, components). Rating rules run only when `op` is given."""
    on_node: dict[str, list] = defaultdict(list)
    for comp in c.components:
        for pin, node in comp.pins.items():
            on_node[node].append((comp, pin))
    opamp_issues = _opamp_inputs(c, on_node)
    reported = {i.nodes[0] for i in opamp_issues}
    issues = [
        *_no_ground(c, on_node), *opamp_issues, *_floating_nodes(c, on_node, reported),
        *_short_sources(c), *_led_no_resistor(c), *_rating_issues(c, op), *_unsupported(c),
    ]
    return sorted(issues, key=lambda i: (i.code, i.components, i.nodes))
