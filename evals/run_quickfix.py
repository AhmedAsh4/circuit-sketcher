"""E1 arm 1: run Quick Fix over the `rule-faults` dev split as a LangSmith experiment.

Run (needs the sim worker, LANGSMITH_API_KEY, model keys, QUICKFIX_MODEL and FALLBACK_MODEL):
    uv run python -m evals.run_quickfix [--limit N]
Every interrupt is approved as proposed. With DATABASE_URL set the runs checkpoint to Postgres.
"""
import argparse
import os
import time
import uuid

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langgraph.types import Command
from langsmith import Client, evaluate

from circuit_sketcher.agents.models import fallback_model, primary_model
from circuit_sketcher.agents.quickfix import build_quickfix
from circuit_sketcher.circuit.netlist import Op
from circuit_sketcher.circuit.schema import Circuit
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.graph.checkpoint import open_checkpointer
from circuit_sketcher.graph.graph import MAX_ROUNDS, UNVERIFIED, build_lab_graph
from circuit_sketcher.sim.client import simulate
from circuit_sketcher.sim.parse import SimResult

from .env import require
from .evaluators.code import edit_ops, fault_fixed, rules_clean, sim_ok
from .prices import PRICES_PER_MTOK, cost_usd_equiv

DATASET = "rule-faults"
SPLIT = "dev"
MAX_CONCURRENCY = 4
APPROVE = Command(resume={"type": "approve"})


def _ngspice_op(circuit: Circuit) -> SimResult:
    return simulate(circuit, [Op()])


def price_usage(usage_by_model: dict[str, dict]) -> float:
    """List-price cost of a run's token usage. Raises KeyError for a model without a price."""
    return sum(cost_usd_equiv(usage, model) for model, usage in usage_by_model.items())


def require_prices(model_names: list[str]) -> None:
    """Stop before any model call when a configured model has no list price.

    A name like `google_genai:gemini-x` is looked up as `gemini-x`, the name providers report back.
    """
    missing = [name for name in model_names if name.split(":", 1)[-1] not in PRICES_PER_MTOK]
    if missing:
        raise SystemExit(f"No list price in evals/prices.py for {', '.join(missing)}. "
                         "Add each (with its source URL and date) under the provider-reported model name.")


def shape_output(values: dict, usage_by_model: dict[str, dict], latency_s: float) -> dict:
    """What the evaluators read, from the finished thread's state."""
    applied = [e for e in values["edits"] if e.author == "quickfix" and e.accepted]
    return {
        "issues": [i.model_dump(mode="json") for i in values["issues"]],
        "sim_error": UNVERIFIED if values.get("verdict") == "unverified" else None,
        "ops": [op.model_dump(mode="json") for e in applied for op in e.ops],
        "rounds": values["rounds"],
        "outcome": values["outcome"],
        "cost_usd_equiv": price_usage(usage_by_model),
        "latency_s": latency_s,
    }


def run_once(lab, circuit: Circuit) -> dict:
    """Run one circuit through the lab graph on a fresh thread, approving each proposal."""
    usage = UsageMetadataCallbackHandler()
    cfg = {"configurable": {"thread_id": uuid.uuid4().hex}, "callbacks": [usage]}
    start = time.monotonic()
    result = lab.invoke({"circuitjs": export_circuitjs(circuit), "request": "fix"}, cfg)
    for _ in range(MAX_ROUNDS):  # one interrupt per round at most
        if not result.get("__interrupt__"):
            break
        result = lab.invoke(APPROVE, cfg)
    return shape_output(lab.get_state(cfg).values, usage.usage_metadata, time.monotonic() - start)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, default=None, help="run only the first N examples")
    args = parser.parse_args(argv)
    require("LANGSMITH_API_KEY")
    model_name = require("QUICKFIX_MODEL")
    require_prices([model_name, require("FALLBACK_MODEL")])
    client = Client()
    with open_checkpointer(os.environ.get("DATABASE_URL")) as saver:
        lab = build_lab_graph(quickfix=build_quickfix(primary_model(), fallback_model()),
                              explain_model=None, sim=_ngspice_op, checkpointer=saver)

        def target(inputs: dict) -> dict:
            return run_once(lab, Circuit.model_validate(inputs["circuit"]))

        data = client.list_examples(dataset_name=DATASET, splits=[SPLIT], limit=args.limit)
        results = evaluate(target, data=data, client=client,
                           evaluators=[fault_fixed, rules_clean, sim_ok, edit_ops],
                           experiment_prefix="e1-quickfix", max_concurrency=MAX_CONCURRENCY,
                           metadata={"arm": "quickfix", "model": model_name})
    print(f"experiment: {results.experiment_name}")


if __name__ == "__main__":
    main()
