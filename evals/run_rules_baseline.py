"""Run the rule checks over the `rule-faults` dataset as a LangSmith experiment.

Run (needs the sim worker and LANGSMITH_API_KEY): uv run python -m evals.run_rules_baseline
"""
from langsmith import evaluate

from circuit_sketcher.circuit.netlist import Op
from circuit_sketcher.circuit.rules import check_rules
from circuit_sketcher.circuit.schema import Circuit
from circuit_sketcher.sim.client import SimError, simulate

from .env import require
from .evaluators.code import detected_expected, sim_ok


def detect(inputs: dict) -> dict:
    circuit = Circuit.model_validate(inputs["circuit"])
    op, sim_error = None, None
    try:
        op = simulate(circuit, [Op()]).op
    except SimError as err:
        sim_error = err.message
    issues = [issue.model_dump(mode="json") for issue in check_rules(circuit, op)]
    return {"issues": issues, "sim_error": sim_error}


def main() -> None:
    require("LANGSMITH_API_KEY")
    results = evaluate(detect, data="rule-faults", evaluators=[detected_expected, sim_ok],
                       experiment_prefix="rules-baseline")
    print(f"experiment: {results.experiment_name}")


if __name__ == "__main__":
    main()
