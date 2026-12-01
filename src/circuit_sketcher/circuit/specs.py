"""Spec targets: which analyses a spec needs, and how each target is measured."""
import math
from dataclasses import dataclass

from ..sim.parse import Plot, SimResult
from .netlist import Ac, Analysis, Op, Tran
from .schema import (
    AcCutoff, Circuit, Current, DcVoltage, DutyCycle, Frequency, GainDb, PowerMargin, Spec,
)

AC_RANGE_NOTE = "1 Hz to 10 MHz"
_CURRENT_KINDS = ("resistor", "diode", "led")
_TRAN_POINTS_PER_PERIOD = 200
_TRAN_PERIODS = 20
_MIN_SWING = 1e-9


class SpecError(Exception):
    """The spec cannot be measured on this circuit. Raised before any simulation."""

    def __init__(self, target_index: int, message: str):
        super().__init__(message)
        self.target_index = target_index
        self.message = message


@dataclass(frozen=True)
class TargetResult:
    kind: str
    measured: float | None
    target: float
    passed: bool
    detail: str


def _references(t) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(nodes, components) a target names."""
    match t:
        case DcVoltage() | Frequency() | DutyCycle():
            return (t.node,), ()
        case Current() | PowerMargin():
            return (), (t.component,)
        case AcCutoff() | GainDb():
            return (t.in_node, t.out_node), ()
    raise TypeError(f"unknown target: {t!r}")


def analyses_for(c: Circuit, spec: Spec) -> list[Analysis]:
    """The analyses the spec needs, de-duplicated. Raises SpecError for a spec the circuit cannot meet."""
    nodes = c.nodes()
    ids = {comp.id: comp for comp in c.components}
    has_ac_source = any(comp.kind == "vsource" and "ac" in comp.params for comp in c.components)
    freqs = [t.target_hz for t in spec.targets if isinstance(t, Frequency)]
    needed: list[str] = []

    def need(name: str) -> None:
        if name not in needed:
            needed.append(name)

    for i, t in enumerate(spec.targets):
        t_nodes, t_comps = _references(t)
        for n in t_nodes:
            if n not in nodes:
                raise SpecError(i, f"node '{n}' is not in the circuit")
        for cid in t_comps:
            if cid not in ids:
                raise SpecError(i, f"component '{cid}' is not in the circuit")
        match t:
            case DcVoltage():
                need("op")
            case Current() | PowerMargin():
                if ids[t.component].kind not in _CURRENT_KINDS:
                    what = "current" if isinstance(t, Current) else "power margin"
                    raise SpecError(i, f"the {what} of {t.component} cannot be measured, only resistors, diodes and LEDs are supported")
                need("op")
            case AcCutoff() | GainDb():
                if not has_ac_source:
                    raise SpecError(i, "AC target needs a source with an AC magnitude")
                need("ac")
            case Frequency():
                need("tran")
            case DutyCycle():
                if not freqs:
                    raise SpecError(i, "a duty cycle target needs a frequency target in the same spec to set the simulation length")
                need("tran")
    out: list[Analysis] = []
    for name in needed:
        if name == "op":
            out.append(Op())
        elif name == "ac":
            out.append(Ac())
        else:
            out.append(Tran(step=1 / (max(freqs) * _TRAN_POINTS_PER_PERIOD), stop=_TRAN_PERIODS / min(freqs)))
    return out


def _within_relative(measured: float, target: float, tol: float) -> bool:
    return abs(measured - target) <= tol * abs(target)


def _no_data(kind: str, target: float, what: str) -> TargetResult:
    return TargetResult(kind, None, target, False, what)


def _node_voltage(op: dict[str, float], node: str) -> float | None:
    return 0.0 if node == "0" else op.get(f"v({node})")


def _branch_current(op: dict[str, float], comp) -> float | None:
    key = f"@d_{comp.id.lower()}[id]" if comp.kind in ("diode", "led") else f"@r_{comp.id.lower()}[i]"
    value = op.get(key)
    return None if value is None else abs(value)


def _dc_voltage(t: DcVoltage, r: SimResult) -> TargetResult:
    if r.op is None:
        return _no_data("dc_voltage", t.target, "no operating point result")
    v = _node_voltage(r.op, t.node)
    if v is None:
        return _no_data("dc_voltage", t.target, f"no voltage for node '{t.node}' in the simulation output")
    ok = _within_relative(v, t.target, t.tol)
    return TargetResult("dc_voltage", v, t.target, ok, f"{t.node} is {v:.4g} V, target {t.target:.4g} V")


def _current(c: Circuit, t: Current, r: SimResult) -> TargetResult:
    if r.op is None:
        return _no_data("current", t.target, "no operating point result")
    i = _branch_current(r.op, c.component(t.component))
    if i is None:
        return _no_data("current", t.target, f"no current for {t.component} in the simulation output")
    ok = _within_relative(i, t.target, t.tol)
    return TargetResult("current", i, t.target, ok, f"{t.component} carries {i:.4g} A, target {t.target:.4g} A")


def _power_margin(c: Circuit, t: PowerMargin, r: SimResult) -> TargetResult:
    comp = c.component(t.component)
    if comp.rating is None or comp.rating.power_w is None:
        return _no_data("power_margin", t.min_ratio, "no power rating")
    if r.op is None:
        return _no_data("power_margin", t.min_ratio, "no operating point result")
    low_pin = "k" if comp.kind in ("diode", "led") else "b"
    va, vb = _node_voltage(r.op, comp.pins["a"]), _node_voltage(r.op, comp.pins[low_pin])
    i = _branch_current(r.op, comp)
    if va is None or vb is None or i is None:
        return _no_data("power_margin", t.min_ratio, f"no voltage or current for {t.component} in the simulation output")
    power = abs(va - vb) * i
    if power == 0:
        return TargetResult("power_margin", None, t.min_ratio, True, f"{t.component} dissipates no power")
    ratio = comp.rating.power_w / power
    return TargetResult("power_margin", ratio, t.min_ratio, ratio >= t.min_ratio,
                        f"{t.component} dissipates {power:.4g} W of {comp.rating.power_w:.4g} W, margin {ratio:.3g}x, need {t.min_ratio:.3g}x")


def _gain_curve(plot: Plot, in_node: str, out_node: str) -> tuple[list[float], list[float]] | None:
    try:
        freqs = [x.real for x in plot.data["frequency"]]
        vin, vout = plot.data[f"v({in_node})"], plot.data[f"v({out_node})"]
    except KeyError:
        return None
    gains = []
    for a, b in zip(vin, vout):
        ratio = abs(b) / abs(a) if abs(a) > 0 else 0.0
        gains.append(20 * math.log10(ratio) if ratio > 0 else -300.0)
    return freqs, gains


def _lerp_log(f_a: float, g_a: float, f_b: float, g_b: float, g: float) -> float:
    """Frequency where the line through (log f_a, g_a) and (log f_b, g_b) reaches level g."""
    la, lb = math.log10(f_a), math.log10(f_b)
    return 10 ** (la + (g - g_a) * (lb - la) / (g_b - g_a))


def _cutoff_hz(freqs: list[float], gains: list[float], response: str) -> float | None:
    peak = max(range(len(gains)), key=gains.__getitem__)
    level = gains[peak] - 3.0
    steps = range(peak + 1, len(gains)) if response == "lowpass" else range(peak - 1, -1, -1)
    prev = peak
    for k in steps:
        if gains[k] <= level:
            return _lerp_log(freqs[prev], gains[prev], freqs[k], gains[k], level)
        prev = k
    return None


def _ac_cutoff(t: AcCutoff, r: SimResult) -> TargetResult:
    curve = _gain_curve(r.ac, t.in_node, t.out_node) if r.ac else None
    if curve is None:
        return _no_data("ac_cutoff", t.target_hz, "no AC analysis result for these nodes")
    hz = _cutoff_hz(*curve, t.response)
    if hz is None:
        return _no_data("ac_cutoff", t.target_hz, f"no -3 dB crossing in {AC_RANGE_NOTE}")
    ok = _within_relative(hz, t.target_hz, t.tol)
    return TargetResult("ac_cutoff", hz, t.target_hz, ok, f"-3 dB point at {hz:.4g} Hz, target {t.target_hz:.4g} Hz")


def _gain_db(t: GainDb, r: SimResult) -> TargetResult:
    curve = _gain_curve(r.ac, t.in_node, t.out_node) if r.ac else None
    if curve is None:
        return _no_data("gain_db", t.target_db, "no AC analysis result for these nodes")
    freqs, gains = curve
    for k in range(1, len(freqs)):
        if freqs[k - 1] <= t.freq_hz <= freqs[k]:
            la, lb = math.log10(freqs[k - 1]), math.log10(freqs[k])
            frac = 0.0 if lb == la else (math.log10(t.freq_hz) - la) / (lb - la)
            g = gains[k - 1] + frac * (gains[k] - gains[k - 1])
            ok = abs(g - t.target_db) <= t.tol_db
            return TargetResult("gain_db", g, t.target_db, ok, f"gain at {t.freq_hz:.4g} Hz is {g:.3g} dB, target {t.target_db:.3g} dB")
    return _no_data("gain_db", t.target_db, f"{t.freq_hz:.4g} Hz is outside the swept range {AC_RANGE_NOTE}")


def _edges(plot: Plot, node: str) -> tuple[list[float], list[float]] | None:
    """Rising and falling threshold crossings in the last half of the samples, or None if the signal is flat."""
    try:
        times = [x.real for x in plot.data["time"]]
        volts = [x.real for x in plot.data[f"v({node})"]]
    except KeyError:
        return None
    half = len(times) // 2
    times, volts = times[half:], volts[half:]
    if len(times) < 3 or max(volts) - min(volts) <= _MIN_SWING:
        return None
    level = (max(volts) + min(volts)) / 2
    rising, falling = [], []
    for k in range(1, len(times)):
        a, b = volts[k - 1], volts[k]
        if a < level <= b:
            rising.append(times[k - 1] + (level - a) * (times[k] - times[k - 1]) / (b - a))
        elif a >= level > b:
            falling.append(times[k - 1] + (a - level) * (times[k] - times[k - 1]) / (a - b))
    return rising, falling


def _frequency(t: Frequency, r: SimResult) -> TargetResult:
    edges = _edges(r.tran, t.node) if r.tran else None
    if edges is None or len(edges[0]) < 2:
        return _no_data("frequency", t.target_hz, f"no oscillation found on node '{t.node}'")
    rising = edges[0]
    hz = (len(rising) - 1) / (rising[-1] - rising[0])
    ok = _within_relative(hz, t.target_hz, t.tol)
    return TargetResult("frequency", hz, t.target_hz, ok, f"{t.node} oscillates at {hz:.4g} Hz, target {t.target_hz:.4g} Hz")


def _duty_cycle(t: DutyCycle, r: SimResult) -> TargetResult:
    edges = _edges(r.tran, t.node) if r.tran else None
    if edges is None or len(edges[0]) < 2:
        return _no_data("duty_cycle", t.target, f"no oscillation found on node '{t.node}'")
    rising, falling = edges
    high = period = 0.0
    for start, end in zip(rising, rising[1:]):
        fall = next((f for f in falling if start < f < end), None)
        if fall is not None:
            high += fall - start
            period += end - start
    if period == 0:
        return _no_data("duty_cycle", t.target, f"no complete cycle found on node '{t.node}'")
    duty = high / period
    return TargetResult("duty_cycle", duty, t.target, abs(duty - t.target) <= t.tol, f"{t.node} duty cycle is {duty:.3g}, target {t.target:.3g}")


def evaluate_spec(c: Circuit, spec: Spec, r: SimResult) -> list[TargetResult]:
    """Score every target against a simulation result. A target the data cannot answer fails with a reason."""
    results = []
    for t in spec.targets:
        match t:
            case DcVoltage():
                results.append(_dc_voltage(t, r))
            case Current():
                results.append(_current(c, t, r))
            case PowerMargin():
                results.append(_power_margin(c, t, r))
            case AcCutoff():
                results.append(_ac_cutoff(t, r))
            case GainDb():
                results.append(_gain_db(t, r))
            case Frequency():
                results.append(_frequency(t, r))
            case DutyCycle():
                results.append(_duty_cycle(t, r))
    return results
