"""Deterministic SPICE netlist builder.

The model never writes netlists. This module emits element lines, models and
analysis cards only: never .control, .include or .lib.
"""
import math
from dataclasses import dataclass
from typing import Sequence

from .schema import Circuit, Component, Kind


class UnsupportedInSim(Exception):
    """The circuit holds a part this builder has no SPICE model for."""


@dataclass(frozen=True)
class Op:
    pass


@dataclass(frozen=True)
class Ac:
    fstart: float = 1.0
    fstop: float = 1e7
    points_per_decade: int = 50


@dataclass(frozen=True)
class Tran:
    step: float
    stop: float


Analysis = Op | Ac | Tran

_NAME_PREFIX: dict[str, str] = {
    "resistor": "R_", "capacitor": "C_", "inductor": "L_", "vsource": "V_", "isource": "I_",
    "diode": "D_", "led": "D_", "npn": "Q_", "pnp": "Q_", "opamp": "XU_", "switch": "R_",
}

_DIODE_MODEL = ".model DIODE D(IS=1e-14 N=1.0 RS=0.1)"
_NPN_MODEL = ".model QNPN NPN(IS=1e-14 BF=200 VAF=100)"
_PNP_MODEL = ".model QPNP PNP(IS=1e-14 BF=200 VAF=100)"
# Gain 1e5 with a smooth tanh clip to 0.1 V inside each rail. A hard max/min clip has a
# zero derivative past the rails, so Newton jumped between rails at 100% feedback (followers).
# The 1 uV input offset decaying over 1 us is a start-up kick: with symmetric rails an
# oscillator's .op lands on its unstable middle point, and without a kick .tran stays there.
_OPAMP_SUBCKT = (
    ".subckt OPAMP inp inn out vcc vee",
    "B1 int 0 V = (V(vcc)+V(vee))/2 + ((V(vcc)-V(vee))/2-0.1)"
    "*tanh(1e5*(V(inp)-V(inn)+1e-6*exp(-time/1e-6))/((V(vcc)-V(vee))/2-0.1))",
    "R1 int out 10",
    "Rin inp inn 1e12",
    ".ends OPAMP",
)
_SWITCH_CLOSED_OHMS = 1e-3
_SWITCH_OPEN_OHMS = 1e9
_THERMAL_VOLTS = 0.025852
_LED_REF_CURRENT = 0.01  # vf is the forward drop at 10 mA
_LED_IS = 1e-22


def spice_name(component_id: str, kind: Kind) -> str:
    if kind == "timer555":
        raise UnsupportedInSim("timer555")
    return _NAME_PREFIX[kind] + component_id


def _n(x: float) -> str:
    x = float(x)
    if not math.isfinite(x):
        raise ValueError(f"non-finite number in netlist: {x}")
    return repr(x)


def _source_spec(q: dict) -> str:
    parts = []
    if "dc" in q:
        parts.append(f"DC {_n(q['dc'])}")
    if "ac" in q:
        parts.append(f"AC {_n(q['ac'])}")
    if "sine" in q:
        parts.append("SIN(" + " ".join(_n(q["sine"][k]) for k in ("offset", "amp", "freq")) + ")")
    if "pulse" in q:
        parts.append("PULSE(" + " ".join(_n(q["pulse"][k]) for k in ("v1", "v2", "td", "tr", "tf", "pw", "per")) + ")")
    return " ".join(parts)


def _element(c: Component) -> str:
    name = spice_name(c.id, c.kind)
    p, q = c.pins, c.params
    match c.kind:
        case "resistor":
            return f"{name} {p['a']} {p['b']} {_n(q['r'])}"
        case "capacitor":
            return f"{name} {p['a']} {p['b']} {_n(q['c'])}"
        case "inductor":
            return f"{name} {p['a']} {p['b']} {_n(q['l'])}"
        case "switch":
            ohms = _SWITCH_CLOSED_OHMS if q.get("closed") else _SWITCH_OPEN_OHMS
            return f"{name} {p['a']} {p['b']} {_n(ohms)}"
        case "vsource":
            return f"{name} {p['p']} {p['n']} {_source_spec(q)}"
        case "isource":
            return f"{name} {p['p']} {p['n']} DC {_n(q['dc'])}"
        case "diode":
            return f"{name} {p['a']} {p['k']} DIODE"
        case "led":
            return f"{name} {p['a']} {p['k']} LED_{c.id}"
        case "npn":
            return f"{name} {p['c']} {p['b']} {p['e']} QNPN"
        case "pnp":
            return f"{name} {p['c']} {p['b']} {p['e']} QPNP"
        case "opamp":
            return f"{name} {p['inp']} {p['inn']} {p['out']} {p['vcc']} {p['vee']} OPAMP"
    raise UnsupportedInSim(c.kind)


def _led_model(c: Component) -> str:
    n = c.params["vf"] / (_THERMAL_VOLTS * math.log(_LED_REF_CURRENT / _LED_IS))
    return f".model LED_{c.id} D(IS=1e-22 N={_n(n)} RS=2)"


def _models(comps: Sequence[Component]) -> list[str]:
    kinds = {c.kind for c in comps}
    out = [_led_model(c) for c in comps if c.kind == "led"]
    if "diode" in kinds:
        out.append(_DIODE_MODEL)
    if "npn" in kinds:
        out.append(_NPN_MODEL)
    if "pnp" in kinds:
        out.append(_PNP_MODEL)
    if "opamp" in kinds:
        out.extend(_OPAMP_SUBCKT)
    return out


def _analysis(a: Analysis) -> str:
    match a:
        case Op():
            return ".op"
        case Ac():
            return f".ac dec {int(a.points_per_decade)} {_n(a.fstart)} {_n(a.fstop)}"
        case Tran():
            return f".tran {_n(a.step)} {_n(a.stop)}"
    raise TypeError(f"unknown analysis: {a!r}")


def _save_line(comps: Sequence[Component]) -> str:
    tokens = [f"@d_{c.id.lower()}[id]" for c in comps if c.kind in ("diode", "led")]
    tokens += [f"@r_{c.id.lower()}[i]" for c in comps if c.kind == "resistor"]
    tokens += [f"@q_{c.id.lower()}[ic]" for c in comps if c.kind in ("npn", "pnp")]
    return " ".join([".save all", *tokens])


def build_netlist(c: Circuit, analyses: Sequence[Analysis]) -> str:
    comps = c.components
    lines = ["* circuit-sketcher"]
    lines += [_element(x) for x in comps]
    lines += _models(comps)
    lines += [_analysis(a) for a in analyses]
    lines += [_save_line(comps), ".end"]
    return "\n".join(lines) + "\n"
