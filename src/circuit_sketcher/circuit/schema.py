"""Circuit JSON schema.

Strict by construction: ids, node names and values are validated here, so
nothing unsafe can reach the SPICE netlist builder.
"""
import re
from typing import Annotated, Literal, Union

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from .units import parse_value

Kind = Literal["resistor", "capacitor", "inductor", "vsource", "isource", "diode", "led",
               "npn", "pnp", "opamp", "timer555", "switch"]

PINS: dict[Kind, tuple[str, ...]] = {
    "resistor": ("a", "b"), "capacitor": ("a", "b"), "inductor": ("a", "b"), "switch": ("a", "b"),
    "vsource": ("p", "n"), "isource": ("p", "n"),
    "diode": ("a", "k"), "led": ("a", "k"),
    "npn": ("c", "b", "e"), "pnp": ("c", "b", "e"),
    "opamp": ("inp", "inn", "out", "vcc", "vee"),
    "timer555": ("gnd", "trig", "out", "reset", "ctrl", "thr", "dis", "vcc"),
}

REQUIRED_PARAMS: dict[Kind, tuple[str, ...]] = {
    "resistor": ("r",), "capacitor": ("c",), "inductor": ("l",), "led": ("vf", "if_max"),
    "vsource": (), "isource": (), "diode": (), "npn": (), "pnp": (), "opamp": (),
    "timer555": (), "switch": (),
}

# Parameter names each kind accepts. Anything else is rejected.
_ALLOWED_PARAMS: dict[str, frozenset[str]] = {
    "resistor": frozenset({"r"}), "capacitor": frozenset({"c"}), "inductor": frozenset({"l"}),
    "vsource": frozenset({"dc", "ac", "sine", "pulse"}), "isource": frozenset({"dc"}),
    "led": frozenset({"vf", "if_max", "color"}), "switch": frozenset({"closed"}),
    "npn": frozenset({"beta"}), "pnp": frozenset({"beta"}),
}
_POSITIVE = frozenset({"r", "c", "l", "vf", "if_max", "beta"})
_STRUCTS = {"sine": ("offset", "amp", "freq"), "pulse": ("v1", "v2", "td", "tr", "tf", "pw", "per")}
_STRUCT_POSITIVE = {"sine": "freq", "pulse": "per"}

_ID_RE = re.compile(r"[A-Z]{1,3}[0-9]{1,3}")
_NODE_RE = re.compile(r"[a-z0-9_]{1,24}")
_COLOR_RE = re.compile(r"[a-z]{1,16}")


def _check_id(v: str) -> str:
    if not _ID_RE.fullmatch(v):
        raise ValueError(f"id {v!r} must be 1 to 3 capital letters then 1 to 3 digits")
    return v


def _check_node(v: str) -> str:
    if not _NODE_RE.fullmatch(v):
        raise ValueError(f"node {v!r} must be 1 to 24 characters from a-z, 0-9 and _")
    return v


Id = Annotated[str, AfterValidator(_check_id)]
Node = Annotated[str, AfterValidator(_check_node)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def _num(owner: str, key: str, value, positive: bool = False) -> float:
    try:
        x = parse_value(value)
    except ValueError as err:
        raise ValueError(f"{owner} params[{key!r}]: {err}") from None
    if positive and x <= 0:
        raise ValueError(f"{owner} params[{key!r}] must be greater than 0")
    return x


def _normalize_params(kind: str, owner: str, params: dict) -> dict:
    allowed = _ALLOWED_PARAMS.get(kind, frozenset())
    out: dict = {}
    for key, value in params.items():
        if key not in allowed:
            raise ValueError(f"{owner} ({kind}) does not take params[{key!r}]")
        if key in _STRUCTS:
            fields = _STRUCTS[key]
            if not isinstance(value, dict) or set(value) != set(fields):
                raise ValueError(f"{owner} params[{key!r}] needs exactly: {', '.join(fields)}")
            out[key] = {f: _num(owner, f"{key}.{f}", value[f], positive=f == _STRUCT_POSITIVE[key])
                        for f in fields}
        elif key == "closed":
            if not isinstance(value, bool):
                raise ValueError(f"{owner} params['closed'] must be true or false")
            out[key] = value
        elif key == "color":
            if not isinstance(value, str) or not _COLOR_RE.fullmatch(value):
                raise ValueError(f"{owner} params['color'] must be 1 to 16 lowercase letters")
            out[key] = value
        else:
            out[key] = _num(owner, key, value, positive=key in _POSITIVE)
    return out


class Rating(_Model):
    power_w: Positive | None = None
    voltage_v: Positive | None = None
    current_a: Positive | None = None


class Box(_Model):
    x1: int
    y1: int
    x2: int
    y2: int


class Component(_Model):
    id: Id
    kind: Kind
    pins: dict[str, Node]
    params: dict[str, float | str | bool | dict] = Field(default_factory=dict)
    tolerance: Annotated[float, Field(ge=0, le=1)] | None = None
    rating: Rating | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data):
        if (isinstance(data, dict) and isinstance(data.get("kind"), str)
                and data["kind"] in PINS and isinstance(data.get("params"), dict)):
            owner = str(data.get("id", "?"))
            return {**data, "params": _normalize_params(data["kind"], owner, data["params"])}
        return data

    @model_validator(mode="after")
    def _check(self):
        expected = PINS[self.kind]
        if set(self.pins) != set(expected):
            raise ValueError(f"{self.id} ({self.kind}) pins must be exactly: {', '.join(expected)}")
        missing = [k for k in REQUIRED_PARAMS[self.kind] if k not in self.params]
        if missing:
            raise ValueError(f"{self.id} ({self.kind}) is missing required params: {', '.join(missing)}")
        if self.kind == "vsource" and not any(k in self.params for k in ("dc", "ac", "sine", "pulse")):
            raise ValueError(f"vsource {self.id} needs at least one of dc, ac, sine, pulse")
        if self.kind == "isource" and "dc" not in self.params:
            raise ValueError(f"isource {self.id} needs the dc param")
        return self


class DcVoltage(_Model):
    kind: Literal["dc_voltage"] = "dc_voltage"
    node: Node
    target: Finite
    tol: NonNegative


class Current(_Model):
    kind: Literal["current"] = "current"
    component: Id
    target: Finite
    tol: NonNegative


class AcCutoff(_Model):
    kind: Literal["ac_cutoff"] = "ac_cutoff"
    in_node: Node
    out_node: Node
    target_hz: Positive
    tol: NonNegative
    response: Literal["lowpass", "highpass"] = "lowpass"


class GainDb(_Model):
    kind: Literal["gain_db"] = "gain_db"
    in_node: Node
    out_node: Node
    freq_hz: Positive
    target_db: Finite
    tol_db: NonNegative


class Frequency(_Model):
    kind: Literal["frequency"] = "frequency"
    node: Node
    target_hz: Positive
    tol: NonNegative


class DutyCycle(_Model):
    kind: Literal["duty_cycle"] = "duty_cycle"
    node: Node
    target: Finite
    tol: NonNegative


class PowerMargin(_Model):
    kind: Literal["power_margin"] = "power_margin"
    component: Id
    min_ratio: Positive


Target = Annotated[
    Union[DcVoltage, Current, AcCutoff, GainDb, Frequency, DutyCycle, PowerMargin],
    Field(discriminator="kind"),
]


class Spec(_Model):
    targets: tuple[Target, ...]


class Issue(_Model):
    code: str
    severity: Literal["error", "warning"]
    components: tuple[str, ...]
    nodes: tuple[str, ...]
    message: str
    coords: tuple[tuple[int, int], ...] = ()


class Drawing(_Model):
    """Wire and ground boxes as imported, in document order. Layout code reads them; the model never does."""

    wires: tuple[Box, ...] = ()
    grounds: tuple[Box, ...] = ()


class Circuit(_Model):
    schema_version: Literal[1]
    title: str = ""
    components: tuple[Component, ...]
    layout: dict[str, Box] = Field(default_factory=dict)
    drawing: Drawing = Field(default_factory=Drawing)
    unsupported: tuple[str, ...] = ()
    # Components the drawing does not show, such as an imported op-amp's supply sources.
    hidden: tuple[str, ...] = ()
    spec: Spec | None = None

    @field_validator("layout")
    @classmethod
    def _layout_keys(cls, v):
        for key in v:
            _check_id(key)
        return v

    @model_validator(mode="after")
    def _unique_ids(self):
        seen: set[str] = set()
        for c in self.components:
            if c.id in seen:
                raise ValueError(f"duplicate component id {c.id}")
            seen.add(c.id)
        unknown = [h for h in self.hidden if h not in seen]
        if unknown:
            raise ValueError(f"hidden lists unknown component ids: {', '.join(unknown)}")
        return self

    def nodes(self) -> set[str]:
        return {n for c in self.components for n in c.pins.values()}

    def component(self, id: str) -> Component:
        for c in self.components:
            if c.id == id:
                return c
        raise KeyError(id)
