"""Graph isomorphism between two circuits, ignoring node names and component ids.

Each circuit becomes a bipartite graph: one vertex per component (labelled with its kind and main value)
and one per node, with an edge per connection labelled by pin role. Ground is a distinct kind of node.
"""
import networkx as nx
from networkx.algorithms.isomorphism import GraphMatcher

from .schema import Circuit, Component

GROUND = "0"
_POLARITY_FREE = frozenset({"resistor", "capacitor", "inductor", "switch"})
_MAIN_VALUE = ("r", "c", "l", "dc")


def _main_value(comp: Component) -> float | None:
    return next((comp.params[key] for key in _MAIN_VALUE if key in comp.params), None)


def _graph(c: Circuit) -> nx.Graph:
    g = nx.Graph()
    for node in c.nodes():
        g.add_node(("node", node), kind="ground" if node == GROUND else "node", value=None)
    for comp in c.components:
        vertex = ("component", comp.id)
        g.add_node(vertex, kind=comp.kind, value=_main_value(comp))
        roles: dict[tuple[str, str], list[str]] = {}
        for pin, node in comp.pins.items():
            roles.setdefault(("node", node), []).append("t" if comp.kind in _POLARITY_FREE else pin)
        # One edge per (component, node) pair, so a part with both pins on one node stays distinguishable.
        for node_vertex, pins in roles.items():
            g.add_edge(vertex, node_vertex, role="".join(sorted(pins)))
    return g


def _close(a: float | None, b: float | None, rel_tol: float) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= rel_tol * max(abs(a), abs(b))


def netlist_match(pred: Circuit, ref: Circuit, value_rel_tol: float = 0.01) -> bool:
    """True when `pred` and `ref` are the same circuit up to renaming, with values within `value_rel_tol`."""
    matcher = GraphMatcher(
        _graph(pred), _graph(ref),
        node_match=lambda a, b: a["kind"] == b["kind"] and _close(a["value"], b["value"], value_rel_tol),
        edge_match=lambda a, b: a["role"] == b["role"],
    )
    return matcher.is_isomorphic()
