"""Engineering-notation values: "4k7", "159n", "1M" (mega), "1m" (milli)."""
import math
import re
import unicodedata

_PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3,
           "k": 1e3, "M": 1e6, "meg": 1e6, "G": 1e9}
_PREFIX_RE = r"(?:(?i:meg)|[pnuµμmkMG])"
_UNIT_RE = re.compile(r"(?:Hz|(?i:ohm)|Ω|F|H|V|A)$")
_SIGN_RE = r"([+-]?)"
# The exponent letter is case-insensitive. There is no "E" prefix, so "1E3" is always 1000.
_PLAIN_RE = re.compile(rf"{_SIGN_RE}(\d+\.?\d*|\.\d+)(?:([eE][+-]?\d+)|({_PREFIX_RE}))?")
_INFIX_RE = re.compile(rf"{_SIGN_RE}(\d+)({_PREFIX_RE})(\d+)")
_SYMBOLS = {-12: "p", -9: "n", -6: "µ", -3: "m", 0: "", 3: "k", 6: "M", 9: "G"}


def _prefix(p: str) -> float:
    return _PREFIX[p.lower() if p.lower() == "meg" else p]


def parse_value(v: str | int | float) -> float:
    """Parse a number or engineering string into SI. Raises ValueError."""
    if isinstance(v, bool):
        raise ValueError(f"not a number: {v!r}")
    if isinstance(v, (int, float)):
        out = float(v)
    elif isinstance(v, str):
        s = _UNIT_RE.sub("", unicodedata.normalize("NFKC", v).strip()).strip()
        if m := _INFIX_RE.fullmatch(s):
            out = float(f"{m[1]}{m[2]}.{m[4]}") * _prefix(m[3])
        elif m := _PLAIN_RE.fullmatch(s):
            out = float(m[1] + m[2] + (m[3] or "")) * (_prefix(m[4]) if m[4] else 1.0)
        else:
            raise ValueError(f"cannot read a value from {v!r}")
    else:
        raise ValueError(f"not a number: {v!r}")
    if not math.isfinite(out):
        raise ValueError(f"value is not finite: {v!r}")
    return out


def format_value(v: float, unit: str = "") -> str:
    """Display form: 4700.0, "Ω" gives "4.7kΩ"."""
    if v == 0:
        return f"0{unit}"
    exp = max(-12, min(9, math.floor(math.log10(abs(v)) / 3) * 3))
    mant = float(f"{v / 10.0 ** exp:.3g}")
    if abs(mant) >= 1000 and exp < 9:
        mant, exp = mant / 1000, exp + 3
    return f"{mant:g}{_SYMBOLS[exp]}{unit}"
