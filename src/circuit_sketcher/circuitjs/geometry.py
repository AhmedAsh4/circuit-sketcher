"""Post positions of multi-pin CircuitJS parts.

Written from observations of the running CircuitJS (scripts/probe_cjs_pins.py, results in
tests/fixtures/circuitjs/pins/), not from upstream source. What the probe showed:
- The part runs from (x1, y1) to (x2, y2). The side offset is perpendicular to that line,
  (-dy, dx) / length, times the sign of the main direction (dx when horizontal, else dy),
  so a part keeps the same side whichever way it points.
- Flag bit 1 mirrors that side. On the op-amp, flag bit 2 halves the input spacing.
- Offsets do not grow with length (checked at two lengths for each part).
- BJT: b at (x1, y1); c and e at (x2, y2) minus and plus 16 along the side.
- Op-amp: out at (x2, y2); inp and inn at (x1, y1) plus and minus 16 (8 when narrow).
Diagonal parts were not probed; the same formula is applied and rounded to whole pixels.
"""
import math

FLAG_MIRROR = 1         # probe --flags-scan: swaps c/e and inp/inn
OPAMP_FLAG_NARROW = 2   # probe --flags-scan: op-amp inputs at +-8 instead of +-16
_BJT_SIDE = 16
_OPAMP_SIDE, _OPAMP_SIDE_NARROW = 16, 8


def _side(x1: int, y1: int, x2: int, y2: int, flags: int) -> tuple[float, float]:
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length == 0:
        raise ValueError("a part has zero length")
    sign = math.copysign(1, dx) if dy == 0 else math.copysign(1, dy)
    if flags & FLAG_MIRROR:
        sign = -sign
    return -dy / length * sign, dx / length * sign


def _at(x: int, y: int, px: float, py: float, k: float) -> tuple[int, int]:
    return round(x + k * px), round(y + k * py)


def posts(tag: str, x1: int, y1: int, x2: int, y2: int, flags: int) -> dict[str, tuple[int, int]]:
    """Pin name to post position for tag `t` (BJT) or `a` (op-amp)."""
    px, py = _side(x1, y1, x2, y2, flags)
    if tag == "t":
        return {"b": (x1, y1), "c": _at(x2, y2, px, py, -_BJT_SIDE), "e": _at(x2, y2, px, py, _BJT_SIDE)}
    if tag == "a":
        side = _OPAMP_SIDE_NARROW if flags & OPAMP_FLAG_NARROW else _OPAMP_SIDE
        return {"inp": _at(x1, y1, px, py, side), "inn": _at(x1, y1, px, py, -side), "out": (x2, y2)}
    raise ValueError(f"no post geometry for tag {tag!r}")
