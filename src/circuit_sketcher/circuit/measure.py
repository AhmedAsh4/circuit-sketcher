"""What the simulator measured on each part, next to the part's limit. Pure functions.

Only values ngspice returned are used: a quantity whose node voltage or device current is missing
from the operating point is left out, never estimated. Currents and voltages across a part are
magnitudes, so they compare directly with the part's limit.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .schema import Circuit, Id

GROUND = "0"


class Measurement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    component: Id
    quantity: Literal["current", "power", "voltage"]
    value: float
    unit: Literal["A", "W", "V"]
    limit: float | None


def measure(c: Circuit, op: dict[str, float] | None) -> list[Measurement]:
    """LED currents, resistor powers, capacitor voltages and op-amp outputs, in component order.

    Empty when `op` is None.
    """
    if op is None:
        return []

    def volts(node: str) -> float | None:
        return 0.0 if node == GROUND else op.get(f"v({node})")

    found = []
    for comp in c.components:
        rating = comp.rating
        if comp.kind == "led":
            amps = op.get(f"@d_{comp.id.lower()}[id]")
            if amps is not None:
                found.append(Measurement(component=comp.id, quantity="current", value=abs(amps), unit="A",
                                         limit=comp.params["if_max"]))
        elif comp.kind == "resistor":
            va, vb = volts(comp.pins["a"]), volts(comp.pins["b"])
            if va is not None and vb is not None:
                found.append(Measurement(component=comp.id, quantity="power", unit="W",
                                         value=(va - vb) ** 2 / comp.params["r"],
                                         limit=rating.power_w if rating else None))
        elif comp.kind == "capacitor":
            va, vb = volts(comp.pins["a"]), volts(comp.pins["b"])
            if va is not None and vb is not None:
                found.append(Measurement(component=comp.id, quantity="voltage", value=abs(va - vb), unit="V",
                                         limit=rating.voltage_v if rating else None))
        elif comp.kind == "opamp":
            out = volts(comp.pins["out"])
            if out is not None:
                found.append(Measurement(component=comp.id, quantity="voltage", value=out, unit="V", limit=None))
    return found
