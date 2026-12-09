"""Wire routing for the CircuitJS export: keep the drawn wires that still fit, route the rest orthogonally.

Pure functions on integer points. CircuitJS joins wires and posts at endpoints only, so a route
must never end on, run along, or pass over another node's point or wire: any of those could join
two nodes on the canvas. `Blocked` holds everything a route of one node must stay clear of.
"""
from collections import defaultdict
from fractions import Fraction

from ..circuit.schema import Box, Drawing

Point = tuple[int, int]
Segment = tuple[Point, Point]

GROUND = "0"
_Z_OFFSETS = range(16, 129, 16)
_BODY_INFLATE = 8  # a multi-pin body is the box around its posts, grown by this much
_WIRE_BODY_CLEARANCE = 24  # preferred perpendicular gap between a routed wire and a parallel body
_GROUND_DROP = 32
_GROUND_DIRECTIONS = ((0, 1), (1, 0), (-1, 0), (0, -1))  # down, right, left, up


def _seg(box: Box) -> Segment:
    return (box.x1, box.y1), (box.x2, box.y2)


def _box(seg: Segment) -> Box:
    (x1, y1), (x2, y2) = seg
    return Box(x1=x1, y1=y1, x2=x2, y2=y2)


class _Union:
    def __init__(self) -> None:
        self._parent: dict[Point, Point] = {}

    def find(self, p: Point) -> Point:
        self._parent.setdefault(p, p)
        while self._parent[p] != p:
            self._parent[p] = self._parent[self._parent[p]]
            p = self._parent[p]
        return p

    def union(self, a: Point, b: Point) -> None:
        self._parent[self.find(a)] = self.find(b)


def _nets(wires: list[Segment]) -> list[list[int]]:
    """Wire indices grouped into nets (wires joined by shared endpoints), in document order."""
    u = _Union()
    for a, b in wires:
        u.union(a, b)
    groups: dict[Point, list[int]] = defaultdict(list)
    for i, (a, _) in enumerate(wires):
        groups[u.find(a)].append(i)
    return list(groups.values())


def _endpoints(wires: list[Segment], idx) -> set[Point]:
    return {p for i in idx for p in wires[i]}


def _prune(wires: list[Segment], keep: set[int], anchors: set[Point]) -> set[int]:
    """Drop, until none is left, a kept wire with an end on no anchor and no other kept wire."""
    keep = set(keep)
    while True:
        degree: dict[Point, int] = defaultdict(int)
        for i in keep:
            for p in wires[i]:
                degree[p] += 1
        dead = {i for i in keep if any(degree[p] == 1 and p not in anchors for p in wires[i])}
        if not dead:
            return keep
        keep -= dead


def kept(drawing: Drawing, post_node: dict[Point, str]) -> tuple[list[Box], list[Box]]:
    """The drawn wires and ground symbols that still fit the edited circuit, in document order.

    A wire net is kept when the component posts it touches all belong to one node; a ground symbol
    on the net counts as touching ground. A net on two nodes, or on no post at all, is dropped whole.
    """
    wires = [_seg(b) for b in drawing.wires]
    ground_posts = {(g.x1, g.y1) for g in drawing.grounds}
    keep: set[int] = set()
    for net in _nets(wires):
        ends = _endpoints(wires, net)
        parts = {post_node[p] for p in ends if p in post_node}
        nodes = parts | ({GROUND} if ends & ground_posts else set())
        if parts and len(nodes) == 1:
            keep.update(net)
    keep = _prune(wires, keep, set(post_node) | ground_posts)
    on_ground_net = set()
    for net in _nets([wires[i] for i in sorted(keep)]):
        ends = _endpoints([wires[i] for i in sorted(keep)], net)
        if any(post_node.get(p) == GROUND for p in ends):
            on_ground_net |= ends
    grounds = [g for g in drawing.grounds
               if post_node.get((g.x1, g.y1)) == GROUND or (g.x1, g.y1) in on_ground_net]
    return [drawing.wires[i] for i in sorted(keep)], grounds


def check_grounds(grounds: list[Box], post_node: dict[Point, str]) -> None:
    """Raise ValueError when a kept ground symbol sits on a post of a node other than ground."""
    for g in grounds:
        node = post_node.get((g.x1, g.y1), GROUND)
        if node != GROUND:
            raise ValueError(f"layout puts a part post of node {node} on a ground symbol at {(g.x1, g.y1)}")


def wire_nets(wires: list[Box], post_node: dict[Point, str]) -> list[tuple[str, list[Segment]]]:
    """Each net of `wires` with the node of the posts it touches. Raises ValueError for a net on two nodes."""
    segs = [_seg(b) for b in wires]
    out = []
    for net in _nets(segs):
        nodes = sorted({post_node[p] for p in _endpoints(segs, net) if p in post_node})
        if len(nodes) != 1:
            raise ValueError(f"drawn wires would join nodes {', '.join(nodes) or 'none'}")
        out.append((nodes[0], [segs[i] for i in net]))
    return out


# Geometry. Points and segments are integer; a segment may be diagonal (old drawings have them).

def _cross(o: Point, a: Point, b: Point) -> int:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on(p: Point, s: Segment) -> bool:
    a, b = s
    return (_cross(a, b, p) == 0 and min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


def _inside(p: Point, s: Segment) -> bool:
    return p not in s and _on(p, s)


def _overlap(s: Segment, t: Segment) -> bool:
    """True when two segments share a stretch of positive length."""
    (a, b), (c, d) = s, t
    if a == b or c == d or _cross(a, b, c) != 0 or _cross(a, b, d) != 0:
        return False
    axis = 0 if a[0] != b[0] else 1
    lo = max(min(a[axis], b[axis]), min(c[axis], d[axis]))
    hi = min(max(a[axis], b[axis]), max(c[axis], d[axis]))
    return lo < hi


def _meet(s: Segment, t: Segment) -> set[tuple[Fraction, Fraction]] | None:
    """Where two segments meet: one point, or None when they share a stretch. Empty when apart."""
    if _overlap(s, t):
        return None
    (a, b), (c, d) = s, t
    pts = {p for p in (a, b) if _on(p, t)} | {p for p in (c, d) if _on(p, s)}
    if pts:
        return {(Fraction(x), Fraction(y)) for x, y in pts}
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    if (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0) and 0 not in (d1, d2, d3, d4):
        k = Fraction(d1, d1 - d2)
        return {(a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1]))}
    return set()


def _shorten(s: Segment, at: Point, by: int) -> Segment | None:
    """`s` (axis-aligned) with `by` px cut off its end `at`; None when nothing is left."""
    a, b = s if s[0] == at else (s[1], s[0])
    length = abs(b[0] - a[0]) + abs(b[1] - a[1])
    if length <= by:
        return None
    step = ((b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1]))
    return (a[0] + step[0] * by, a[1] + step[1] * by), b


def _enters_open_box(s: Segment, box: tuple[int, int, int, int]) -> bool:
    (x1, y1), (x2, y2) = s
    lx, ly, hx, hy = box
    return min(x1, x2) < hx and max(x1, x2) > lx and min(y1, y2) < hy and max(y1, y2) > ly


class Blocked:
    """What routes must avoid: other nodes' points and wires, any post mid-wire, and part bodies.

    `post_node` maps every part post to its node. `nets` are (node, segments) of kept wires.
    `bodies` are the posts of each part: two posts give the segment between them, more give the
    box around them grown by 8 px. `grounds` are ground symbol segments (post first).
    """

    def __init__(self, post_node: dict[Point, str], nets: list[tuple[str, list[Segment]]] = (),
                 bodies: list[tuple[Point, ...]] = (), grounds: list[Segment] = ()) -> None:
        self.posts = dict(post_node)
        self.points: dict[Point, set[str]] = defaultdict(set)
        self.segments: list[tuple[Segment, str]] = []
        for p, node in post_node.items():
            self.points[p].add(node)
        for node, segs in nets:
            for s in segs:
                self.add(s, node)
        for s in grounds:
            self.points[s[0]].add(GROUND)
            self.segments.append((s, GROUND))
        self.two_pin: list[Segment] = []
        self.multi_pin: list[tuple[tuple[int, int, int, int], tuple[Point, ...]]] = []
        for posts in bodies:
            if len(posts) == 2:
                self.two_pin.append((posts[0], posts[1]))
            else:
                xs, ys = [p[0] for p in posts], [p[1] for p in posts]
                k = _BODY_INFLATE
                self.multi_pin.append(((min(xs) - k, min(ys) - k, max(xs) + k, max(ys) + k), posts))

    def add(self, s: Segment, node: str) -> None:
        self.segments.append((s, node))
        for p in s:
            self.points[p].add(node)

    def _own(self, p: Point, node: str) -> bool:
        return self.posts.get(p) == node

    def _own_at(self, pt: tuple[Fraction, Fraction], node: str) -> bool:
        x, y = pt
        return x.denominator == 1 and y.denominator == 1 and self._own((int(x), int(y)), node)

    def joins(self, s: Segment, node: str) -> bool:
        """True when `s` could join `node` to another node in CircuitJS, or cut a post off mid-wire."""
        for p, owners in self.points.items():
            if owners - {node} and _on(p, s):
                return True
        if any(_inside(p, s) for p in self.posts):
            return True
        return any(owner != node and (_overlap(s, t) or _inside(s[0], t) or _inside(s[1], t))
                   for t, owner in self.segments)

    def allows(self, s: Segment, node: str) -> bool:
        if s[0] == s[1]:
            return True
        if self.joins(s, node):
            return False
        for body in self.two_pin:
            met = _meet(s, body)
            if met is None or not all(self._own_at(pt, node) for pt in met):
                return False
        for box, posts in self.multi_pin:
            rest: Segment | None = s
            for end in s:
                if rest is not None and end in posts and self._own(end, node) and end in rest:
                    rest = _shorten(rest, end, _BODY_INFLATE)
            if rest is not None and _enters_open_box(rest, box):
                return False
        return True


def _paths(p: Point, q: Point) -> list[list[Point]]:
    """Candidate routes from p to q: straight when aligned, the two Ls, then Zs (middle leg offset from p)."""
    out = []
    if p[0] == q[0] or p[1] == q[1]:
        out.append([p, q])
    out += [[p, (q[0], p[1]), q], [p, (p[0], q[1]), q]]
    for d in _Z_OFFSETS:
        for sign in (1, -1):
            x, y = p[0] + sign * d, p[1] + sign * d
            out.append([p, (x, p[1]), (x, q[1]), q])
            out.append([p, (p[0], y), (q[0], y), q])
    return out


class NoRoute(ValueError):
    """No straight, L or Z route exists; raised instead of the fallback when routing is strict."""


def wire_runs_beside_body(s: Segment, body: Segment, margin: int = _WIRE_BODY_CLEARANCE) -> bool:
    """True when axis-aligned `s` runs parallel to `body` inside its span closer than `margin` px."""
    (sx1, sy1), (sx2, sy2) = s
    (bx1, by1), (bx2, by2) = body
    if sx1 == sx2 and bx1 == bx2 and 0 < abs(sx1 - bx1) < margin:
        return max(min(sy1, sy2), min(by1, by2) + _BODY_INFLATE) < min(max(sy1, sy2), max(by1, by2) - _BODY_INFLATE)
    if sy1 == sy2 and by1 == by2 and 0 < abs(sy1 - by1) < margin:
        return max(min(sx1, sx2), min(bx1, bx2) + _BODY_INFLATE) < min(max(sx1, sx2), max(bx1, bx2) - _BODY_INFLATE)
    return False


def _route(p: Point, q: Point, node: str, blocked: Blocked, strict: bool = False) -> list[Segment]:
    fallback: list[Segment] | None = None
    for path in _paths(p, q):
        segs = [(a, b) for a, b in zip(path, path[1:]) if a != b]
        if segs and all(blocked.allows(s, node) for s in segs):
            if fallback is None:
                fallback = segs
            if not any(wire_runs_beside_body(s, b) for s in segs for b in blocked.two_pin):
                return segs
    if fallback is not None:
        return fallback
    if strict:
        raise NoRoute(f"no orthogonal route for node {node} from {p} to {q}")
    # ponytail: diagonal fallback, add a grid router (A*) if the corpus test ever hits it
    if blocked.joins((p, q), node):
        raise ValueError(f"no route for node {node} from {p} to {q} that keeps the other nodes apart")
    return [(p, q)]


def connect(groups: list[set[Point]], node: str, blocked: Blocked, strict: bool = False) -> list[Box]:
    """Wires joining `groups` of one node: Prim by Manhattan distance, each link the first legal shape.

    With `strict`, a link with no orthogonal route raises NoRoute instead of taking the fallback.
    """
    groups = [g for g in groups if g]
    if len(groups) < 2:
        return []
    tree, rest = set(groups[0]), [set(g) for g in groups[1:]]
    out: list[Box] = []
    while rest:
        _, p, q, j = min((abs(p[0] - q[0]) + abs(p[1] - q[1]), p, q, j)
                         for j, g in enumerate(rest) for q in sorted(g) for p in sorted(tree))
        tree |= rest.pop(j)
        if p == q:
            continue
        for s in _route(p, q, node, blocked, strict):
            blocked.add(s, node)
            out.append(_box(s))
    return out


def connect_all(post_node: dict[Point, str], nets: list[tuple[str, list[Segment]]], bodies: list[tuple[Point, ...]],
                grounds: list[Segment], strict: bool = False) -> tuple[Blocked, list[Box]]:
    """New wires for every node but ground, in sorted node order, and the `Blocked` they leave behind."""
    blocked = Blocked(post_node, nets, bodies, grounds)
    wires = [w for node in sorted(set(post_node.values()) - {GROUND})
             for w in connect(node_groups(node, post_node, nets), node, blocked, strict)]
    return blocked, wires


def node_groups(node: str, post_node: dict[Point, str], nets: list[tuple[str, list[Segment]]]) -> list[set[Point]]:
    """The points of `node` that are already joined: each kept net with its posts, each lone post alone."""
    u = _Union()
    points = {p for p, n in post_node.items() if n == node}
    for owner, segs in nets:
        if owner != node:
            continue
        for a, b in segs:
            u.union(a, b)
            points |= {a, b}
    groups: dict[Point, set[Point]] = defaultdict(set)
    for p in sorted(points):
        groups[u.find(p)].add(p)
    return sorted(groups.values(), key=min)


def new_grounds(post_node: dict[Point, str], nets: list[tuple[str, list[Segment]]], grounds: list[Box],
                blocked: Blocked) -> list[Box]:
    """A ground symbol for each ground group that has none: at its lowest, then leftmost, post."""
    have = {(g.x1, g.y1) for g in grounds}
    out = []
    for group in node_groups(GROUND, post_node, nets):
        if group & have:
            continue
        posts = [p for p in group if post_node.get(p) == GROUND]
        x, y = min(posts, key=lambda p: (-p[1], p[0]))
        segs = [((x, y), (x + dx * _GROUND_DROP, y + dy * _GROUND_DROP)) for dx, dy in _GROUND_DIRECTIONS]
        # A ground symbol joins only at its own post, so falling back to down cannot merge nodes.
        seg = next((s for s in segs if blocked.allows(s, GROUND)), segs[0])
        blocked.add(seg, GROUND)
        out.append(_box(seg))
    return out
