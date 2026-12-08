"""Placement for the CircuitJS export: drawn parts stay put, new and displaced parts go beside their neighbours.

A part with a layout box keeps it unless it is displaced: one of its posts sits on a point that a
post of another node, or a kept wire or ground symbol of another node, also uses (a reconnected
pin does this). Every other part is placed one at a time, the part with the most placed neighbours
first, on the 16 px grid near the points of its nodes. The cheapest legal candidate wins; a post on
a same-node post or kept wire end costs nothing, which makes a series insert land in the gap a
dropped wire left. Of the cheapest legal candidates, the first the router can wire without its
fallback wins; cost alone can box a post in between two bodies.
"""
from collections import Counter, defaultdict
from collections.abc import Iterator

from ..circuit.schema import Box, Circuit, Component
from . import route
from .geometry import posts
from .xml_import import (
    TAG_BJT, TAG_CAPACITOR, TAG_DIODE, TAG_INDUCTOR, TAG_LED, TAG_OPAMP, TAG_RESISTOR, TAG_SOURCE, TAG_SWITCH,
)

Point = route.Point
Segment = route.Segment
Rect = tuple[int, int, int, int]  # open interior: x_lo, y_lo, x_hi, y_hi

# Pin at (x1, y1) first, then the pin at (x2, y2), matching the importer.
TWO_PIN = {
    "resistor": (TAG_RESISTOR, ("a", "b")), "capacitor": (TAG_CAPACITOR, ("a", "b")),
    "inductor": (TAG_INDUCTOR, ("a", "b")), "switch": (TAG_SWITCH, ("a", "b")),
    "vsource": (TAG_SOURCE, ("n", "p")), "diode": (TAG_DIODE, ("a", "k")), "led": (TAG_LED, ("a", "k")),
}
MULTI_PIN = {"npn": (TAG_BJT, 32), "pnp": (TAG_BJT, 32), "opamp": (TAG_OPAMP, 64)}  # tag, drawn length

GROUND = route.GROUND
_GRID = 16
_WINDOW = 128           # candidates lie this far around the neighbour points
_DEFAULT_LENGTH = 128   # two-pin length when no drawn two-pin part says otherwise
_MISALIGNED = 16        # extra cost when a post and its nearest node point share no axis
_CLEARANCE = 8          # a two-pin body is shrunk this much at each post end
_HALF_WIDTH = 8         # and is this wide to each side of its axis
_INFLATE = 8            # a multi-pin body is the box around its posts, grown by this much
_FIRST = (96, 96)       # where the first part of an empty sheet goes
_SLOT_GAP = 128         # a part with no placed neighbour goes this far right of the drawing
_SLOT_ROWS = 64         # rows of 16 px tried for that slot
_ROUTE_TRIES = 16       # legal candidates tried for a sheet the router can wire without its fallback


def pin_posts(comp: Component, box: Box) -> dict[str, Point]:
    if comp.kind in TWO_PIN:
        first, second = TWO_PIN[comp.kind][1]
        return {first: (box.x1, box.y1), second: (box.x2, box.y2)}
    return posts(MULTI_PIN[comp.kind][0], box.x1, box.y1, box.x2, box.y2, 0)


def _body(comp: Component, pts: tuple[Point, ...]) -> Rect:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if comp.kind not in TWO_PIN:
        return min(xs) - _INFLATE, min(ys) - _INFLATE, max(xs) + _INFLATE, max(ys) + _INFLATE
    if xs[0] == xs[1]:
        return xs[0] - _HALF_WIDTH, min(ys) + _CLEARANCE, xs[0] + _HALF_WIDTH, max(ys) - _CLEARANCE
    if ys[0] == ys[1]:
        return min(xs) + _CLEARANCE, ys[0] - _HALF_WIDTH, max(xs) - _CLEARANCE, ys[0] + _HALF_WIDTH
    return min(xs) + _CLEARANCE, min(ys) + _CLEARANCE, max(xs) - _CLEARANCE, max(ys) - _CLEARANCE


def _inside(p: Point, r: Rect) -> bool:
    return r[0] < p[0] < r[2] and r[1] < p[1] < r[3]


def _rects_meet(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _wire_enters(s: Segment, rect: Rect, own: tuple[Point, ...]) -> bool:
    """True when `s` enters the open `rect`, after cutting 8 px off any end on one of the body's own posts."""
    rest: Segment | None = s
    aligned = s[0][0] == s[1][0] or s[0][1] == s[1][1]  # old drawings can hold diagonal wires; never cut those
    for end in s:
        if aligned and rest is not None and end in own and end in rest:
            rest = route._shorten(rest, end, _INFLATE)
    return rest is not None and route._enters_open_box(rest, rect)


class _Sheet:
    """Everything already on the canvas that a new part must land beside, but not on."""

    def __init__(self) -> None:
        self.point_nodes: dict[Point, set[str]] = defaultdict(set)
        self.targets: dict[str, set[Point]] = defaultdict(set)
        self.wires: list[Segment] = []          # kept wires and ground symbols
        self.grounds: list[Segment] = []        # ground symbols: only the first point is a post
        self.bodies: list[tuple[Rect, tuple[Point, ...]]] = []
        self.two_pin: list[Segment] = []
        self.posts: dict[Point, str] = {}
        self.part_posts: list[tuple[Point, ...]] = []
        self.nets: list[tuple[str, list[Segment]]] = []

    def add_net(self, node: str, segs: list[Segment]) -> None:
        self.nets.append((node, segs))
        for s in segs:
            self._add_wire(s, node)

    def _add_wire(self, s: Segment, node: str) -> None:
        self.wires.append(s)
        for p in s:
            self.point_nodes[p].add(node)
            self.targets[node].add(p)

    def add_ground(self, s: Segment) -> None:
        self.wires.append(s)
        self.grounds.append(s)
        self.point_nodes[s[0]].add(GROUND)

    def add_part(self, comp: Component, pin_points: dict[str, Point]) -> None:
        pts = tuple(pin_points.values())
        for pin, p in pin_points.items():
            self.point_nodes[p].add(comp.pins[pin])
            self.targets[comp.pins[pin]].add(p)
            self.posts[p] = comp.pins[pin]
        self.part_posts.append(pts)
        self.bodies.append((_body(comp, pts), pts))
        if comp.kind in TWO_PIN:
            self.two_pin.append((pts[0], pts[1]))

    def routes_with(self, comp: Component, pin_points: dict[str, Point]) -> bool:
        """True when the router wires the sheet plus this part without its fallback."""
        post_node = {**self.posts, **{p: comp.pins[pin] for pin, p in pin_points.items()}}
        try:
            route.connect_all(post_node, self.nets, [*self.part_posts, tuple(pin_points.values())], self.grounds,
                              strict=True)
        except route.NoRoute:
            return False
        return True

    def empty(self) -> bool:
        return not self.point_nodes

    def cost(self, comp: Component, pin_points: dict[str, Point]) -> int:
        total = 0
        for pin, (x, y) in pin_points.items():
            pts = self.targets.get(comp.pins[pin])
            if pts:
                total += min(abs(x - a) + abs(y - b) + (_MISALIGNED if x != a and y != b else 0) for a, b in pts)
        return total

    def legal(self, comp: Component, pin_points: dict[str, Point]) -> bool:
        own = tuple(pin_points.values())
        for pin, p in pin_points.items():
            if self.point_nodes.get(p, set()) - {comp.pins[pin]}:
                return False
            if any(route._inside(p, s) for s in self.wires) or any(p == g[1] for g in self.grounds):
                return False
            if any(_inside(p, r) and p not in theirs for r, theirs in self.bodies):
                return False
            if any(route._inside(p, s) for s in self.two_pin):
                return False
        rect = _body(comp, own)
        if any(_rects_meet(rect, r) for r, _ in self.bodies):
            return False
        if any(_wire_enters(s, rect, own) for s in self.wires):
            return False
        if any(_inside(p, rect) and p not in own for p in self.point_nodes):
            return False
        if comp.kind in TWO_PIN and any(route._inside(p, (own[0], own[1])) for p in self.point_nodes):
            return False
        return True


def _keepers(c: Circuit, drawn: list[Component]) -> tuple[list[Component], list[Box], list[Box]]:
    """Laid-out parts that keep their boxes, with the kept wires and ground symbols they hold."""
    keep = [x for x in drawn if x.id in c.layout]
    order = {x.id: i for i, x in enumerate(drawn)}
    while True:
        claims: dict[Point, list[tuple[str, int, str]]] = defaultdict(list)
        for x in keep:
            for pin, p in pin_posts(x, c.layout[x.id]).items():
                claims[p].append((x.pins[pin], order[x.id], x.id))
        out = _losers(claims)
        if not out:
            post_node = {p: cl[0][0] for p, cl in claims.items()}
            wires, grounds = route.kept(c.drawing, post_node)
            out = _on_foreign_wire(claims, post_node, wires, grounds)
        if not out:
            return keep, wires, grounds
        keep = [x for x in keep if x.id not in out]


def _losers(claims: dict[Point, list[tuple[str, int, str]]]) -> set[str]:
    """Parts with a post on a point another node holds: the node with most posts there wins, ties to the first part."""
    out = set()
    for cl in claims.values():
        count = Counter(n for n, _, _ in cl)
        if len(count) < 2:
            continue
        win = max(count, key=lambda n: (count[n], -min(i for m, i, _ in cl if m == n)))
        out |= {part for n, _, part in cl if n != win}
    return out


def _on_foreign_wire(claims, post_node: dict[Point, str], wires: list[Box], grounds: list[Box]) -> set[str]:
    """Parts with a post on a kept wire or ground symbol of another node."""
    lines = [(s, node) for node, segs in route.wire_nets(wires, post_node) for s in segs]
    lines += [(((g.x1, g.y1), (g.x2, g.y2)), GROUND) for g in grounds]
    out = set()
    for p, node in post_node.items():
        if any(owner != node and route._on(p, s) for s, owner in lines):
            out |= {part for _, _, part in claims[p]}
    return out


def _length(c: Circuit, keep: list[Component]) -> int:
    """The length most common among drawn axis-aligned two-pin parts (shortest on a tie), else 128."""
    counts = Counter()
    for x in keep:
        b = c.layout[x.id]
        if x.kind in TWO_PIN and (b.x1 == b.x2) != (b.y1 == b.y2):
            counts[abs(b.x2 - b.x1) + abs(b.y2 - b.y1)] += 1
    if not counts:
        return _DEFAULT_LENGTH
    return min(counts, key=lambda n: (-counts[n], n))


def _shapes(comp: Component, gx: int, gy: int, length: int) -> Iterator[Box]:
    """Boxes whose posts' top-left corner is (gx, gy), in orientation order."""
    if comp.kind in TWO_PIN:
        yield Box(x1=gx, y1=gy + length, x2=gx, y2=gy)  # vertical, first pin at the bottom
        yield Box(x1=gx, y1=gy, x2=gx, y2=gy + length)  # vertical, first pin at the top
        yield Box(x1=gx, y1=gy, x2=gx + length, y2=gy)  # horizontal, first pin at the left
        yield Box(x1=gx + length, y1=gy, x2=gx, y2=gy)  # horizontal, first pin at the right
        return
    span = MULTI_PIN[comp.kind][1]
    pts = posts(MULTI_PIN[comp.kind][0], 0, 0, span, 0, 0).values()
    dx, dy = min(p[0] for p in pts), min(p[1] for p in pts)
    yield Box(x1=gx - dx, y1=gy - dy, x2=gx - dx + span, y2=gy - dy)


def _snap(v: int) -> int:
    return -(-v // _GRID) * _GRID


def _best(sheet: _Sheet, comp: Component, length: int) -> Box:
    near = [p for n in _drawn_nodes(comp) for p in sheet.targets.get(n, ())]
    if near:
        xs, ys = [p[0] for p in near], [p[1] for p in near]
        ranked = []
        for gy in range(_snap(min(ys) - _WINDOW), max(ys) + _WINDOW + 1, _GRID):
            for gx in range(_snap(min(xs) - _WINDOW), max(xs) + _WINDOW + 1, _GRID):
                for k, box in enumerate(_shapes(comp, gx, gy, length)):
                    pts = pin_posts(comp, box)
                    ranked.append((sheet.cost(comp, pts), gy, gx, k, box, pts))
        ranked.sort(key=lambda r: r[:4])
        legal = (box for *_, box, pts in ranked if sheet.legal(comp, pts))
        tried = [box for _, box in zip(range(_ROUTE_TRIES), legal)]
        for box in tried:
            if sheet.routes_with(comp, pin_posts(comp, box)):
                return box
        if tried:
            return tried[0]  # nothing tried routes cleanly: keep the cheapest and let the router fall back
    if sheet.empty():
        return next(_shapes(comp, *_FIRST, length))
    return _slot(sheet, comp, length)


def _slot(sheet: _Sheet, comp: Component, length: int) -> Box:
    """The first legal place right of everything on the sheet, top row first."""
    xs, ys = [p[0] for p in sheet.point_nodes], [p[1] for p in sheet.point_nodes]
    gx, top = _snap(max(xs) + _SLOT_GAP), _snap(min(ys))
    for gy in range(top, top + _SLOT_ROWS * _GRID, _GRID):
        for box in _shapes(comp, gx, gy, length):
            if sheet.legal(comp, pin_posts(comp, box)):
                return box
    raise ValueError(f"{comp.id}: no free place for it right of the drawing")


def place(c: Circuit, drawn: list[Component]) -> dict[str, Box]:
    """A box for every part in `drawn`: laid-out parts keep theirs unless displaced, the rest go beside their neighbours."""
    # ponytail: exhaustive search over a local window, about 4k candidates a part; index the obstacles if export of a 400-element circuit exceeds 200 ms
    keep, wires, grounds = _keepers(c, drawn)
    boxes = {x.id: c.layout[x.id] for x in keep}
    sheet = _Sheet()
    post_node = {p: x.pins[pin] for x in keep for pin, p in pin_posts(x, boxes[x.id]).items()}
    for node, segs in route.wire_nets(wires, post_node):
        sheet.add_net(node, segs)
    for g in grounds:
        sheet.add_ground(((g.x1, g.y1), (g.x2, g.y2)))
    for x in keep:
        sheet.add_part(x, pin_posts(x, boxes[x.id]))
    length = _length(c, keep)
    todo = [x for x in drawn if x.id not in boxes]
    while todo:
        x = max(todo, key=lambda x: (_placed_neighbours(x, drawn, boxes), -todo.index(x)))
        todo.remove(x)
        boxes[x.id] = _best(sheet, x, length)
        sheet.add_part(x, pin_posts(x, boxes[x.id]))
    return boxes


def _drawn_nodes(x: Component) -> set[str]:
    pins = TWO_PIN[x.kind][1] if x.kind in TWO_PIN else ("inp", "inn", "out", "b", "c", "e")
    return {x.pins[p] for p in pins if p in x.pins}


def _placed_neighbours(x: Component, drawn: list[Component], boxes: dict[str, Box]) -> int:
    mine = _drawn_nodes(x)
    return sum(1 for y in drawn if y.id in boxes and y.id != x.id and mine & _drawn_nodes(y))
