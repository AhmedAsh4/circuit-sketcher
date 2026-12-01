"""Read a small SPICE netlist into a Circuit. R, C, L, V, I, D and Q are supported; anything else
is listed in `Circuit.unsupported`.

SPICE number suffixes are read the SPICE way (`1M` is one milli, `1meg` is one mega), unlike
`units.parse_value`, which is for the app's own inputs where `1M` means mega.
"""
import re
from decimal import Decimal

from .schema import Circuit, Component

_GROUND_NAMES = frozenset({"0", "gnd"})
_EXPONENT = {"t": 12, "g": 9, "k": 3, "m": -3, "u": -6, "µ": -6, "μ": -6, "n": -9, "p": -12, "f": -15}
_NUMBER = re.compile(r"([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)([^\W\d_]*)", re.IGNORECASE)
_SOURCE_PARTS = re.compile(r"(?:sin|pulse)\s*\([^)]*\)|\S+", re.IGNORECASE)
_PULSE_FIELDS = ("v1", "v2", "td", "tr", "tf", "pw", "per")
_MAX_UNSUPPORTED_CHARS = 100
_MAX_TITLE_CHARS = 120
_MAX_ID_NUMBER = 999


def spice_number(token: str) -> float:
    match = _NUMBER.fullmatch(token.strip())
    if not match:
        raise ValueError(f"not a SPICE number: {token!r}")
    suffix = match.group(2).lower()
    if suffix.startswith("meg"):
        exponent = 6
    elif suffix.startswith("mil"):
        return float(Decimal(match.group(1)) * Decimal("25.4e-6"))
    else:
        exponent = _EXPONENT.get(suffix[:1], 0)
    return float(Decimal(match.group(1)).scaleb(exponent))


def _node(name: str) -> str:
    lowered = name.lower()
    return "0" if lowered in _GROUND_NAMES else re.sub(r"[^a-z0-9_]", "_", lowered)[:24]


def _component_id(name: str, used: set[str]) -> str:
    upper = name.upper()
    prefix = upper[0]
    digits = re.search(r"\d+", upper)
    if digits:
        candidate = f"{prefix}{int(digits.group()[-3:])}"
        if candidate not in used:
            return candidate
    for number in range(1, _MAX_ID_NUMBER + 1):
        if f"{prefix}{number}" not in used:
            return f"{prefix}{number}"
    raise ValueError(f"no free id for prefix {prefix}")


def _logical_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        line = re.split(r"[;$]", raw, maxsplit=1)[0].strip()
        if not line or line.startswith("*"):
            continue
        if line.startswith("+") and lines:
            lines[-1] += " " + line[1:].strip()
        else:
            lines.append(line)
    return lines


def _model_types(lines: list[str]) -> dict[str, str]:
    models = {}
    for line in lines:
        parts = re.split(r"[\s()]+", line)
        if parts[0].lower() == ".model" and len(parts) >= 3:
            models[parts[1].lower()] = parts[2].lower()
    return models


def _source_params(rest: str, allow_ac_and_waves: bool) -> dict:
    params: dict = {}
    items = _SOURCE_PARTS.findall(rest)
    i = 0
    while i < len(items):
        word = items[i].lower()
        if word == "dc" and i + 1 < len(items):
            params["dc"] = spice_number(items[i + 1])
            i += 2
        elif word == "ac" and allow_ac_and_waves:
            has_value = i + 1 < len(items) and _NUMBER.fullmatch(items[i + 1]) is not None
            params["ac"] = spice_number(items[i + 1]) if has_value else 1.0
            i += 2 if has_value else 1
        elif allow_ac_and_waves and word.startswith(("sin", "pulse")):
            name, _, args = items[i].partition("(")
            values = [spice_number(a) for a in args.rstrip(") ").split()]
            if name.strip().lower() == "sin":
                if len(values) < 3:
                    raise ValueError("SIN needs offset, amplitude and frequency")
                params["sine"] = dict(zip(("offset", "amp", "freq"), values))
            else:
                if len(values) < len(_PULSE_FIELDS):
                    raise ValueError("PULSE needs seven values")
                params["pulse"] = dict(zip(_PULSE_FIELDS, values))
            i += 1
        elif "dc" not in params and _NUMBER.fullmatch(items[i]):
            params["dc"] = spice_number(items[i])
            i += 1
        else:
            raise ValueError(f"unsupported source term {items[i]!r}")
    if not params:
        raise ValueError("source without a value")
    return params


def _element(line: str, models: dict[str, str]) -> tuple[str, dict[str, str], dict]:
    """Returns (kind, pins, params) or raises ValueError."""
    letter = line[0].upper()
    if letter in "VI":
        head = line.split(None, 3)
        if len(head) < 4:
            raise ValueError("source needs two nodes and a value")
        pins = {"p": _node(head[1]), "n": _node(head[2])}
        return ("vsource" if letter == "V" else "isource"), pins, _source_params(head[3], letter == "V")
    tokens = line.split()
    if letter in "RCL" and len(tokens) >= 4:
        kind, key = {"R": ("resistor", "r"), "C": ("capacitor", "c"), "L": ("inductor", "l")}[letter]
        return kind, {"a": _node(tokens[1]), "b": _node(tokens[2])}, {key: spice_number(tokens[3])}
    if letter == "D" and len(tokens) >= 4:
        return "diode", {"a": _node(tokens[1]), "k": _node(tokens[2])}, {}
    if letter == "Q" and len(tokens) >= 5:
        model = next((models[t.lower()] for t in tokens[4:] if t.lower() in models), None)
        if model not in ("npn", "pnp"):
            raise ValueError("BJT model is not an NPN or PNP model card")
        return model, {"c": _node(tokens[1]), "b": _node(tokens[2]), "e": _node(tokens[3])}, {}
    raise ValueError(f"unsupported element {letter}")


def _first_line_is_title(line: str) -> bool:
    return not line.startswith(".") and not re.search(r"\d", line.split()[0])


def parse_spice_netlist(text: str) -> Circuit:
    lines = _logical_lines(text)
    title = ""
    if lines and _first_line_is_title(lines[0]):
        title = lines.pop(0)[:_MAX_TITLE_CHARS]
    models = _model_types(lines)
    components: list[Component] = []
    unsupported: list[str] = []
    used: set[str] = set()
    skip_depth = 0
    for line in lines:
        lowered = line.lower()
        if lowered.startswith(".subckt"):
            skip_depth += 1
        elif lowered.startswith(".ends"):
            skip_depth = max(0, skip_depth - 1)
        elif skip_depth or line.startswith("."):
            continue
        else:
            try:
                kind, pins, params = _element(line, models)
                comp = Component(id=_component_id(line.split()[0], used), kind=kind, pins=pins, params=params)
            except ValueError:
                unsupported.append(line[:_MAX_UNSUPPORTED_CHARS])
                continue
            used.add(comp.id)
            components.append(comp)
    return Circuit(schema_version=1, title=title, components=tuple(components), unsupported=tuple(unsupported))
