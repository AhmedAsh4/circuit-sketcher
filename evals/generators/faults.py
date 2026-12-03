"""Deterministic fault injection: break a clean template with typed edits and record which rule must fire."""
import random
from dataclasses import dataclass
from typing import Callable

from circuit_sketcher.circuit.edits import AddComponent, EditOp, ReconnectPin, RemoveComponent, SetParam, apply_edits
from circuit_sketcher.circuit.schema import Circuit, Component

from ..templates import TEMPLATES

OVERLOAD_DIVISOR = 1000
OVERLOAD_POWER_W = 0.125
SCALE_RANGE = (0.5, 2.0)
LIFTED_GROUND = "gnd_lifted"
_SCALED_PARAM = {"resistor": "r", "capacitor": "c", "inductor": "l", "vsource": "dc"}


@dataclass(frozen=True)
class FaultExample:
    id: str
    family: str
    circuit: Circuit
    expected_codes: tuple[str, ...]
    components: tuple[str, ...]
    needs_sim: bool


@dataclass(frozen=True)
class _Plan:
    ops: tuple[EditOp, ...]
    code: str
    components: tuple[str, ...]


def _first(c: Circuit, kind: str) -> Component:
    return next(x for x in c.components if x.kind == kind)


def _remove_series_resistor(c: Circuit, rng: random.Random, k: int) -> _Plan:
    led = _first(c, "led")
    anode_source = _first(c, "vsource").pins["p"]
    ops = (RemoveComponent(component="R1"), ReconnectPin(component=led.id, pin="a", node=anode_source))
    return _Plan(ops, "LED_NO_RESISTOR", (led.id,))


def _detach_pin(c: Circuit, rng: random.Random, k: int) -> _Plan:
    part = rng.choice([x for x in c.components if x.kind in ("resistor", "capacitor")])
    pin = rng.choice(sorted(part.pins))
    return _Plan((ReconnectPin(component=part.id, pin=pin, node=f"f{k}"),), "FLOATING_NODE", (part.id,))


def _lift_ground(c: Circuit, rng: random.Random, k: int) -> _Plan:
    ops = tuple(ReconnectPin(component=x.id, pin=pin, node=LIFTED_GROUND)
                for x in c.components for pin, node in x.pins.items() if node == "0")
    return _Plan(ops, "NO_GROUND", tuple(sorted({op.component for op in ops})))


def _short_source(c: Circuit, rng: random.Random, k: int) -> _Plan:
    source = rng.choice([x for x in c.components if x.kind == "vsource"])
    return _Plan((ReconnectPin(component=source.id, pin="p", node=source.pins["n"]),), "SHORT_SOURCE", (source.id,))


def _overload_resistor(c: Circuit, rng: random.Random, k: int) -> _Plan:
    resistors = [x for x in c.components if x.kind == "resistor"]
    first = resistors[0].model_dump()
    first["params"]["r"] /= OVERLOAD_DIVISOR
    first["rating"] = {**(first["rating"] or {}), "power_w": OVERLOAD_POWER_W}
    ops = (RemoveComponent(component=resistors[0].id), AddComponent(component=Component.model_validate(first)),
           *(SetParam(component=x.id, param="r", value=x.params["r"] / OVERLOAD_DIVISOR) for x in resistors[1:]))
    return _Plan(ops, "OVER_RATING_POWER", (resistors[0].id,))


def _float_opamp_input(c: Circuit, rng: random.Random, k: int) -> _Plan:
    amp = _first(c, "opamp")
    return _Plan((ReconnectPin(component=amp.id, pin="inp", node=f"f{k}"),), "OPAMP_INPUT_FLOATING", (amp.id,))


_INJECTORS: dict[str, Callable[[Circuit, random.Random, int], _Plan]] = {
    "remove_series_resistor": _remove_series_resistor,
    "detach_pin": _detach_pin,
    "lift_ground": _lift_ground,
    "short_source": _short_source,
    "overload_resistor": _overload_resistor,
    "float_opamp_input": _float_opamp_input,
}
_ONLY_FOR = {
    "remove_series_resistor": ("led_driver",),
    "overload_resistor": ("led_driver", "divider"),
    "float_opamp_input": ("noninverting",),
}
_PAIRS = [(family, name) for family in TEMPLATES for name in _INJECTORS if family in _ONLY_FOR.get(name, tuple(TEMPLATES))]


def _scaling_ops(c: Circuit, plan: _Plan, rng: random.Random) -> tuple[EditOp, ...]:
    """Scale one part the fault does not touch by x0.5 to x2, so no two examples share values."""
    touched = {op.component.id if isinstance(op, AddComponent) else op.component for op in plan.ops}
    candidates = [x for x in c.components
                  if x.id not in touched and _SCALED_PARAM.get(x.kind) in x.params]
    if not candidates:
        return ()
    part = rng.choice(candidates)
    param = _SCALED_PARAM[part.kind]
    scaled = float(f"{part.params[param] * rng.uniform(*SCALE_RANGE):.4g}")
    return (SetParam(component=part.id, param=param, value=scaled),)


def generate_faults(n: int, seed: int) -> list[FaultExample]:
    """`n` fault examples, cycling over every applicable (template, injector) pair. Same seed, same output."""
    rng = random.Random(seed)
    examples = []
    for i in range(n):
        family, name = _PAIRS[i % len(_PAIRS)]
        k = i // len(_PAIRS)
        template = TEMPLATES[family]
        plan = _INJECTORS[name](template, rng, k)
        circuit = apply_edits(template, (*_scaling_ops(template, plan, rng), *plan.ops))
        examples.append(FaultExample(f"{family}-{name}-{k}", family, circuit, (plan.code,), plan.components,
                                     needs_sim=name == "overload_resistor"))
    return examples
