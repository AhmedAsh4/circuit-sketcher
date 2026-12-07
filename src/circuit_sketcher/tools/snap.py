"""Nearest preferred resistor or capacitor value."""
import math
from typing import Literal

from langchain.tools import tool

_SERIES = {
    "E12": (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2),
    "E24": (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0,
            3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1),
}


def snap(value: float, series: str) -> float:
    """Nearest value in the series by ratio, in any decade. Raises ValueError."""
    if series not in _SERIES:
        raise ValueError(f"unknown series {series!r}, use E12 or E24")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"value must be a positive number, got {value!r}")
    exponent = int(f"{value:e}".split("e")[1])
    mantissa = value / 10.0 ** exponent
    # 10.0 stands for the first value of the next decade, which can be the nearest for 9.5 and up.
    best = min((*_SERIES[series], 10.0), key=lambda m: abs(math.log(m / mantissa)))
    return float(f"{best}e{exponent}")


@tool
def snap_to_series(value: float, series: Literal["E12", "E24"] = "E24") -> float:
    """Round a component value to the nearest standard E12 or E24 value, in ohms or farads."""
    return snap(value, series)
