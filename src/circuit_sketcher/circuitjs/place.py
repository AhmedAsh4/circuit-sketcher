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
from collections.abc import Iterator, Sequence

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
_HALO_HALF = 24         # parallel parts closer than 48 px get a heavy crowding penalty
_COMFY_HALF = 32        # parallel parts closer than 64 px get a gentle crowding penalty
_OPAMP_TRI = 32         # op-amp triangle extends this far perpendicular to its centerline
_MIN_BRIDGE = 64        # shortest aligned series bridge between existing targets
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


def _is_vert(pts: tuple[Point, ...]) -> bool:
    return len(pts) == 2 and pts[0][0] == pts[1][0]


def _is_horiz(pts: tuple[Point, ...]) -> bool:
    return len(pts) == 2 and pts[0][1] == pts[1][1]


def _parallel_rect(pts: tuple[Point, ...], half: int) -> Rect:
    (x1, y1), (x2, y2) = pts
    if x1 == x2:
        lo, hi = sorted((y1, y2))
        return x1 - half, lo + _CLEARANCE, x1 + half, hi - _CLEARANCE
    if y1 == y2:
        lo, hi = sorted((x1, x2))
        return lo + _CLEARANCE, y1 - half, hi - _CLEARANCE, y1 + half
    return min(x1, x2) + _CLEARANCE, min(y1, y2) + _CLEARANCE, max(x1, x2) - _CLEARANCE, max(y1, y2) - _CLEARANCE


def _perp_rect(comp: Component, pts: tuple[Point, ...], half: int) -> Rect:
    """Visual halo with end inset capped so perpendicular L=64 parts sharing a post stay clear."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if comp.kind == "opamp":
        cx_lo, cx_hi, cy_lo, cy_hi = min(xs), max(xs), min(ys), max(ys)
        if cx_hi - cx_lo >= cy_hi - cy_lo:
            mid = (cy_lo + cy_hi) // 2
            return cx_lo - _INFLATE, mid - _OPAMP_TRI - _INFLATE, cx_hi + _INFLATE, mid + _OPAMP_TRI + _INFLATE
        mid = (cx_lo + cx_hi) // 2
        return mid - _OPAMP_TRI - _INFLATE, cy_lo - _INFLATE, mid + _OPAMP_TRI + _INFLATE, cy_hi + _INFLATE
    if comp.kind not in TWO_PIN:
        return min(xs) - 16, min(ys) - 16, max(xs) + 16, max(ys) + 16
    (x1, y1), (x2, y2) = pts
    if x1 == x2:
        lo, hi = sorted((y1, y2))
        ep = min(half, max(4, (hi - lo) // 2 - 4))
        h = min(half, ep)
        return x1 - h, lo + ep, x1 + h, hi - ep
    if y1 == y2:
        lo, hi = sorted((x1, x2))
        ep = min(half, max(4, (hi - lo) // 2 - 4))
        h = min(half, ep)
        return lo + ep, y1 - h, hi - ep, y1 + h
    return min(x1, x2) + _CLEARANCE, min(y1, y2) + _CLEARANCE, max(x1, x2) - _CLEARANCE, max(y1, y2) - _CLEARANCE


def _parts_crowd(c1: Component, p1: tuple[Point, ...], c2: Component, p2: tuple[Point, ...], half: int) -> bool:
    """True when two placed parts crowd each other within `half` px of visual clearance."""
    if c1.kind in TWO_PIN and c2.kind in TWO_PIN and ((_is_vert(p1) and _is_vert(p2)) or (_is_horiz(p1) and _is_horiz(p2))):
        return _rects_meet(_parallel_rect(p1, half), _parallel_rect(p2, half))
    return _rects_meet(_perp_rect(c1, p1, half), _perp_rect(c2, p2, half))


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
        self.placed: list[tuple[Component, tuple[Point, ...]]] = []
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
        self.placed.append((comp, pts))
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

    def _pin_cost(self, comp: Component, pin_points: dict[str, Point]) -> int:
        total = 0
        gnd_targets = self.targets.get(GROUND, ())
        for pin, (x, y) in pin_points.items():
            node = comp.pins[pin]
            pts = self.targets.get(node)
            if not pts:
                continue
            if node == GROUND:
                # Ground uses local <g> symbols rather than long horizontal wires to distant ground posts.
                if (x, y) in gnd_targets:
                    total -= 8
                else:
                    total += min(abs(y - b) for _, b in pts) // 4
            else:
                total += min(abs(x - a) + abs(y - b) + (_MISALIGNED if x != a and y != b else 0) for a, b in pts)
        return total

    def _schematic_penalty(self, comp: Component, pin_points: dict[str, Point], sig_near: Sequence[Point]) -> int:
        pen = 0
        pts = tuple(pin_points.values())
        if any(_parts_crowd(comp, pts, oc, opts, _HALO_HALF) for oc, opts in self.placed):
            pen += 256
        elif any(_parts_crowd(comp, pts, oc, opts, _COMFY_HALF) for oc, opts in self.placed):
            pen += 32
        if comp.kind not in TWO_PIN:
            return pen
        if any(route.wire_runs_beside_body(w, (pts[0], pts[1])) for w in self.wires):
            pen += 48
        first_pin, second_pin = TWO_PIN[comp.kind][1]
        p1, p2 = pin_points[first_pin], pin_points[second_pin]
        n1, n2 = comp.pins[first_pin], comp.pins[second_pin]
        vertical = p1[0] == p2[0]
        horizontal = p1[1] == p2[1]
        has_gnd = (n1 == GROUND) != (n2 == GROUND)

        if comp.kind == "vsource":
            if vertical:
                if p1[1] < p2[1]:  # negative pin above positive pin is upside down
                    pen += 384
            else:
                pen += 128
            sig_pin = second_pin if n2 != GROUND else first_pin
            sig_targets = self.targets.get(comp.pins[sig_pin], ())
            if sig_targets and pin_points[sig_pin][0] > min(a for a, _ in sig_targets):
                pen += 48
        elif has_gnd:
            g_pt = p1 if n1 == GROUND else p2
            s_pt = p2 if n1 == GROUND else p1
            if vertical:
                if g_pt[1] < s_pt[1]:  # ground pin at the top forces ground symbol away from bottom rail
                    pen += 256
            elif g_pt not in self.targets.get(GROUND, ()):
                pen += 64
        else:
            if vertical:
                pen += 24
            if comp.kind in ("led", "diode") and ((vertical and p1[1] > p2[1]) or (horizontal and p1[0] > p2[0])):
                pen += 48
            if sig_near and max(p1[0], p2[0]) <= min(a for a, _ in sig_near):
                pen += 8

        for pin, pt in pin_points.items():
            if comp.pins[pin] != GROUND:
                continue
            gseg = (pt, (pt[0], pt[1] + route._GROUND_DROP))
            if vertical and pt[1] == min(p1[1], p2[1]):
                pen += 128
            elif any(_wire_enters(gseg, r, (pt,)) for r, _ in self.bodies) or any(
                route._on(p, gseg) and p != pt for p in self.point_nodes
            ):
                pen += 96
        return pen

    def cost(self, comp: Component, pin_points: dict[str, Point], sig_near: Sequence[Point] = ()) -> int:
        return self._pin_cost(comp, pin_points) + self._schematic_penalty(comp, pin_points, sig_near)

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
    """Boxes whose posts' top-left corner is (gx, gy), in schematic orientation order."""
    if comp.kind == "vsource":
        yield Box(x1=gx, y1=gy + length, x2=gx, y2=gy)  # vertical upright: p at top, n at bottom
        yield Box(x1=gx, y1=gy, x2=gx + length, y2=gy)  # horizontal, first pin at the left
        yield Box(x1=gx + length, y1=gy, x2=gx, y2=gy)  # horizontal, first pin at the right
        yield Box(x1=gx, y1=gy, x2=gx, y2=gy + length)  # vertical upside down
        return
    if comp.kind in TWO_PIN:
        yield Box(x1=gx, y1=gy, x2=gx + length, y2=gy)  # horizontal, first pin at the left
        yield Box(x1=gx + length, y1=gy, x2=gx, y2=gy)  # horizontal, first pin at the right
        yield Box(x1=gx, y1=gy, x2=gx, y2=gy + length)  # vertical, first pin at the top
        yield Box(x1=gx, y1=gy + length, x2=gx, y2=gy)  # vertical, first pin at the bottom
        return
    span = MULTI_PIN[comp.kind][1]
    pts = posts(MULTI_PIN[comp.kind][0], 0, 0, span, 0, 0).values()
    dx, dy = min(p[0] for p in pts), min(p[1] for p in pts)
    yield Box(x1=gx - dx, y1=gy - dy, x2=gx - dx + span, y2=gy - dy)


def _bridge_boxes(comp: Component, sheet: _Sheet, length: int) -> list[Box]:
    """Axis-aligned series placements spanning directly between existing targets of both signal pins."""
    if comp.kind not in TWO_PIN or comp.kind == "vsource":
        return []
    first_pin, second_pin = TWO_PIN[comp.kind][1]
    n1, n2 = comp.pins[first_pin], comp.pins[second_pin]
    if GROUND in (n1, n2) or n1 == n2:
        return []
    pts1, pts2 = sheet.targets.get(n1, ()), sheet.targets.get(n2, ())
    max_span = max(length, _DEFAULT_LENGTH)
    out: list[Box] = []
    for a in pts1:
        for b in pts2:
            if (a[0] == b[0]) != (a[1] == b[1]):
                d = abs(a[0] - b[0]) + abs(a[1] - b[1])
                if _MIN_BRIDGE <= d <= max_span and d % _GRID == 0 and d != length:
                    out.append(Box(x1=a[0], y1=a[1], x2=b[0], y2=b[1]))
    return out


def _snap(v: int) -> int:
    return -(-v // _GRID) * _GRID


def _best(sheet: _Sheet, comp: Component, length: int) -> Box:
    sig_near = [p for n in _drawn_nodes(comp) - {GROUND} for p in sheet.targets.get(n, ())]
    near = sig_near or [p for n in _drawn_nodes(comp) for p in sheet.targets.get(n, ())]
    if near:
        xs, ys = [p[0] for p in near], [p[1] for p in near]
        ranked = []
        seen: set[tuple[int, int, int, int]] = set()
        for box in _bridge_boxes(comp, sheet, length):
            key = (box.x1, box.y1, box.x2, box.y2)
            if key in seen:
                continue
            seen.add(key)
            pts = pin_posts(comp, box)
            ranked.append((sheet.cost(comp, pts, sig_near), min(box.y1, box.y2), min(box.x1, box.x2), -1, box, pts))
        for gy in range(_snap(min(ys) - _WINDOW), max(ys) + _WINDOW + 1, _GRID):
            for gx in range(_snap(min(xs) - _WINDOW), max(xs) + _WINDOW + 1, _GRID):
                for k, box in enumerate(_shapes(comp, gx, gy, length)):
                    key = (box.x1, box.y1, box.x2, box.y2)
                    if key in seen:
                        continue
                    seen.add(key)
                    pts = pin_posts(comp, box)
                    ranked.append((sheet.cost(comp, pts, sig_near), gy, gx, k, box, pts))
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
        x = max(todo, key=lambda x: _neighbour_priority(x, drawn, boxes, todo.index(x)))
        todo.remove(x)
        boxes[x.id] = _best(sheet, x, length)
        sheet.add_part(x, pin_posts(x, boxes[x.id]))
    return boxes


def _drawn_nodes(x: Component) -> set[str]:
    pins = TWO_PIN[x.kind][1] if x.kind in TWO_PIN else ("inp", "inn", "out", "b", "c", "e")
    return {x.pins[p] for p in pins if p in x.pins}


def _neighbour_priority(x: Component, drawn: list[Component], boxes: dict[str, Box], index: int) -> tuple[int, int, int, int]:
    mine = _drawn_nodes(x)
    sig_mine = mine - {GROUND}
    sig_n = sum(1 for y in drawn if y.id in boxes and y.id != x.id and bool(sig_mine & _drawn_nodes(y)))
    gnd_n = sum(1 for y in drawn if y.id in boxes and y.id != x.id and bool((mine & {GROUND}) & _drawn_nodes(y)))
    return sig_n, gnd_n, int(not boxes and x.kind == "vsource"), -index
