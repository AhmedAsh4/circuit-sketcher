"""Unit cases for the router: kept wires, orthogonal links and the merge guards."""
import pytest

from circuit_sketcher.circuit.schema import Box, Drawing
from circuit_sketcher.circuitjs.route import Blocked, check_grounds, connect, kept


def _box(x1, y1, x2, y2):
    return Box(x1=x1, y1=y1, x2=x2, y2=y2)


def _t(boxes):
    return sorted((b.x1, b.y1, b.x2, b.y2) for b in boxes)


def _segments(boxes):
    return [((b.x1, b.y1), (b.x2, b.y2)) for b in boxes]


def _on(p, seg):
    (ax, ay), (bx, by) = seg
    return (bx - ax) * (p[1] - ay) == (by - ay) * (p[0] - ax) and min(ax, bx) <= p[0] <= max(ax, bx) \
        and min(ay, by) <= p[1] <= max(ay, by)


def test_aligned_pair_gives_one_segment():
    out = connect([{(0, 0)}, {(64, 0)}], "a", Blocked({(0, 0): "a", (64, 0): "a"}))
    assert _t(out) == [(0, 0, 64, 0)]


def test_same_point_twice_gives_nothing():
    assert connect([{(0, 0)}, {(0, 0)}], "a", Blocked({(0, 0): "a"})) == []


def test_blocked_l_takes_the_other_bend():
    # The bend at (64, 0) is a foreign post, so the route bends at (0, 64).
    posts = {(0, 0): "a", (64, 64): "a", (64, 0): "b"}
    out = connect([{(0, 0)}, {(64, 64)}], "a", Blocked(posts))
    assert _t(out) == [(0, 0, 0, 64), (0, 64, 64, 64)]


def test_both_ls_blocked_gives_a_z():
    posts = {(0, 0): "a", (64, 64): "a", (64, 0): "b", (0, 64): "c"}
    out = connect([{(0, 0)}, {(64, 64)}], "a", Blocked(posts))
    assert len(out) == 3
    assert all(b.x1 == b.x2 or b.y1 == b.y2 for b in out)
    assert not any(_on(p, s) for s in _segments(out) for p in ((64, 0), (0, 64)))


def test_aligned_pair_with_a_post_between_goes_around():
    posts = {(0, 0): "a", (128, 0): "a", (64, 0): "b"}
    out = connect([{(0, 0)}, {(128, 0)}], "a", Blocked(posts))
    assert out and all(b.x1 == b.x2 or b.y1 == b.y2 for b in out)
    assert not any(_on((64, 0), s) for s in _segments(out))


def test_route_never_passes_through_a_foreign_post():
    posts = {(0, 0): "a", (128, 128): "a"}
    posts.update({(64, 0): "b", (0, 64): "b", (64, 64): "b", (128, 0): "c"})
    out = connect([{(0, 0)}, {(128, 128)}], "a", Blocked(posts))
    foreign = [p for p, n in posts.items() if n != "a"]
    assert out and not any(_on(p, s) for s in _segments(out) for p in foreign)


def test_no_collinear_overlap_with_a_foreign_wire():
    # A foreign wire lies on the straight path; the route must not run along it.
    blocked = Blocked({(0, 0): "a", (128, 0): "a", (32, 64): "b"}, nets=[("b", [((32, 0), (96, 0))])])
    out = connect([{(0, 0)}, {(128, 0)}], "a", blocked)
    assert out
    for (a, b) in _segments(out):
        assert not (a[1] == b[1] == 0 and min(a[0], b[0]) < 96 and max(a[0], b[0]) > 32)


def test_end_on_a_foreign_wire_interior_is_blocked():
    blocked = Blocked({(0, 0): "a"}, nets=[("b", [((-64, 64), (64, 64))])])
    assert not blocked.allows(((0, 0), (0, 64)), "a")
    assert blocked.allows(((0, 0), (0, 32)), "a")


def test_crossing_a_foreign_wire_is_allowed():
    blocked = Blocked({(0, 0): "a"}, nets=[("b", [((-64, 64), (64, 64))])])
    assert blocked.allows(((0, 0), (0, 128)), "a")


def test_two_pin_body_is_entered_only_at_its_own_post():
    blocked = Blocked({(0, 0): "a", (0, 128): "b"}, bodies=[((0, 0), (0, 128))])
    assert blocked.allows(((-64, 0), (0, 0)), "a")
    assert not blocked.allows(((-64, 64), (64, 64)), "a")  # crosses the body
    assert not blocked.allows(((0, 0), (0, 64)), "a")  # runs along it


def test_new_segments_block_later_nodes():
    blocked = Blocked({(0, 0): "a", (128, 0): "a", (64, -64): "b", (64, 64): "b"})
    connect([{(0, 0)}, {(128, 0)}], "a", blocked)
    assert not blocked.allows(((64, -64), (64, 0)), "b")  # would end on a's new wire


def test_net_touching_two_nodes_is_dropped():
    drawing = Drawing(wires=(_box(0, 0, 64, 0), _box(64, 0, 64, 64)))
    wires, _ = kept(drawing, {(0, 0): "a", (64, 64): "b"})
    assert wires == []


def test_net_on_one_node_is_kept():
    drawing = Drawing(wires=(_box(0, 0, 64, 0), _box(64, 0, 64, 64)))
    wires, _ = kept(drawing, {(0, 0): "a", (64, 64): "a"})
    assert _t(wires) == [(0, 0, 64, 0), (64, 0, 64, 64)]


def test_net_with_no_post_is_dropped():
    drawing = Drawing(wires=(_box(0, 0, 64, 0),))
    assert kept(drawing, {(500, 500): "a"}) == ([], [])


def test_stub_left_by_a_removed_part_is_pruned():
    # (0,0) and (128,0) are posts; the branch to (64,64) went to a removed part.
    drawing = Drawing(wires=(_box(0, 0, 64, 0), _box(64, 0, 128, 0), _box(64, 0, 64, 64)))
    wires, _ = kept(drawing, {(0, 0): "a", (128, 0): "a"})
    assert _t(wires) == [(0, 0, 64, 0), (64, 0, 128, 0)]


def test_ground_symbol_on_a_net_reconnected_off_ground_drops_the_net():
    drawing = Drawing(wires=(_box(0, 0, 64, 0),), grounds=(_box(64, 0, 64, 32),))
    assert kept(drawing, {(0, 0): "a"}) == ([], [])


def test_ground_symbols_kept_on_ground_posts_and_ground_nets():
    drawing = Drawing(wires=(_box(0, 0, 64, 0),), grounds=(_box(64, 0, 64, 32), _box(200, 0, 200, 32),
                                                           _box(300, 0, 300, 32)))
    wires, grounds = kept(drawing, {(0, 0): "0", (200, 0): "0", (300, 0): "a"})
    assert _t(wires) == [(0, 0, 64, 0)]
    assert _t(grounds) == [(64, 0, 64, 32), (200, 0, 200, 32)]


def test_diagonal_fallback_that_would_merge_raises():
    # Every orthogonal shape is boxed in, and the diagonal runs through b's post at (64, 64).
    posts = {(0, 0): "a", (128, 128): "a", (64, 64): "b", (128, 0): "b", (0, 128): "b",
             (128, 112): "b", (112, 128): "b", (128, 16): "b", (16, 128): "b"}
    posts.update({(d, 0): "c" for d in range(16, 129, 16) if (d, 0) not in posts})
    posts.update({(0, d): "c" for d in range(16, 129, 16) if (0, d) not in posts})
    posts.update({(-d, 0): "c" for d in range(16, 129, 16)})
    posts.update({(0, -d): "c" for d in range(16, 129, 16)})
    with pytest.raises(ValueError):
        connect([{(0, 0)}, {(128, 128)}], "a", Blocked(posts))


def test_diagonal_fallback_ending_on_a_foreign_wire_interior_is_a_merge():
    blocked = Blocked({(0, 0): "a"}, nets=[("b", [((-64, 64), (64, 64))])])
    assert blocked.joins(((0, 0), (0, 64)), "a") and blocked.joins(((-32, 32), (0, 64)), "a")
    assert not blocked.joins(((0, 0), (32, 32)), "a")


def test_kept_ground_symbol_on_a_post_of_another_node_raises():
    grounds = [_box(0, 0, 0, 32)]
    check_grounds(grounds, {(0, 0): "0"})
    check_grounds(grounds, {})
    with pytest.raises(ValueError):
        check_grounds(grounds, {(0, 0): "a"})


def test_route_prefers_offset_clear_of_parallel_two_pin_body():
    posts = {(0, 0): "a", (192, 0): "a", (128, 0): "b"}
    out = connect([{(0, 0)}, {(192, 0)}], "a", Blocked(posts, bodies=[((0, 0), (128, 0))]))
    assert out
    horizontal_ys = [b.y1 for b in out if b.y1 == b.y2 and min(b.x1, b.x2) < 128 < max(b.x1, b.x2)]
    assert horizontal_ys and all(abs(y) >= 24 for y in horizontal_ys)


def test_route_falls_back_to_16px_offset_when_wider_offsets_are_blocked():
    posts = {(0, 0): "a", (192, 0): "a", (128, 0): "b"}
    posts.update({(64, s * d): "c" for d in range(32, 129, 16) for s in (1, -1)})
    out = connect([{(0, 0)}, {(192, 0)}], "a", Blocked(posts, bodies=[((0, 0), (128, 0))]))
    assert out and all(b.x1 == b.x2 or b.y1 == b.y2 for b in out)
    assert any(b.y1 == b.y2 and abs(b.y1) == 16 for b in out)
