"""One check of a drawn circuit: import, static rules, then a bounded operating-point sim."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from .circuit.measure import Measurement, measure
from .circuit.netlist import Op, UnsupportedInSim
from .circuit.rules import check_rules
from .circuit.schema import Circuit, Issue
from .circuitjs.xml_import import import_circuitjs
from .sim.client import SimError, simulate
from .sim.parse import SimResult

_SOURCE_KINDS = ("vsource", "isource")
# Shared by all requests. A sim past its budget keeps its thread until httpx times out (12 s).
_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="sim")


@dataclass(frozen=True)
class CheckResult:
    circuit: Circuit
    issues: list[Issue]
    sim_ok: bool
    sim_error: str | None
    measurements: list[Measurement] = field(default_factory=list)


def _default_sim(c: Circuit) -> SimResult:
    return simulate(c, [Op()])


def _run_sim(sim: Callable[[Circuit], SimResult], c: Circuit, budget_s: float) -> tuple[SimResult | None, str | None]:
    future = _EXECUTOR.submit(sim, c)
    try:
        return future.result(timeout=budget_s), None
    except TimeoutError:
        future.cancel()
        return None, f"The simulation took longer than {budget_s:g} s, so only the drawing was checked."
    except UnsupportedInSim as err:
        return None, f"The simulator cannot model a {err} yet, so only the drawing was checked."
    except SimError as err:
        return None, f"The simulation did not run: {err.message}"


def run_check(xml: str, sim: Callable[[Circuit], SimResult] | None = _default_sim,
              sim_budget_s: float = 3.0) -> CheckResult:
    """Raises CircuitJSImportError for unreadable input. Sim failures come back in `sim_error`."""
    imported = import_circuitjs(xml)
    return check_circuit(imported.circuit, imported.unsupported_nodes, sim, sim_budget_s)


def check_circuit(c: Circuit, unsupported_nodes: frozenset[str] = frozenset(),
                  sim: Callable[[Circuit], SimResult] | None = _default_sim,
                  sim_budget_s: float = 3.0) -> CheckResult:
    """Static rules, then a bounded operating-point sim when there is a source and no error."""
    if not c.components:
        return CheckResult(c, [], False, None)

    def rules(op: dict[str, float] | None = None) -> list[Issue]:
        # A pin wired only to an unsupported part is not floating: the warning already covers it.
        return [i for i in check_rules(c, op)
                if not (i.code == "FLOATING_NODE" and set(i.nodes) <= unsupported_nodes)]

    issues = rules()
    has_source = any(x.kind in _SOURCE_KINDS for x in c.components)
    if sim is None or not has_source or any(i.severity == "error" for i in issues):
        return CheckResult(c, issues, False, None)
    result, error = _run_sim(sim, c, sim_budget_s)
    if result is None:
        return CheckResult(c, issues, False, error)
    issues += [i for i in rules(result.op) if i not in issues]
    return CheckResult(c, issues, True, None, measure(c, result.op))
