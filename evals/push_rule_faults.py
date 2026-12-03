"""Create or update the LangSmith dataset `rule-faults` (50 seeded fault examples). Idempotent.

Run: uv run python -m evals.push_rule_faults
"""
from langsmith import Client

from .env import require
from .generators.faults import generate_faults

DATASET = "rule-faults"
N_EXAMPLES = 50
SEED = 7
N_DEV = 30


def build_examples() -> list[dict]:
    ordered = sorted(generate_faults(N_EXAMPLES, SEED), key=lambda e: e.id)
    return [
        {
            "inputs": {"circuit": e.circuit.model_dump(mode="json")},
            "outputs": {"expected_codes": list(e.expected_codes), "components": list(e.components)},
            "metadata": {"family": e.family, "needs_sim": e.needs_sim, "fault_id": e.id, "seed": SEED},
            "split": "dev" if i < N_DEV else None,
        }
        for i, e in enumerate(ordered)
    ]


def main() -> None:
    require("LANGSMITH_API_KEY")
    client = Client()
    wanted = build_examples()
    if client.has_dataset(dataset_name=DATASET):
        have = {ex.metadata.get("fault_id") for ex in client.list_examples(dataset_name=DATASET)}
    else:
        client.create_dataset(DATASET, description="Seeded rule-check faults: a clean template with one injected fault.")
        have = set()
    missing = [ex for ex in wanted if ex["metadata"]["fault_id"] not in have]
    stale = have - {ex["metadata"]["fault_id"] for ex in wanted}
    if stale:
        print(f"warning: {len(stale)} examples in {DATASET} are not in the generator output and were left alone")
    if not missing:
        print(f"{DATASET} already has all {len(wanted)} examples, nothing to do")
        return
    client.create_examples(dataset_name=DATASET, examples=missing)
    print(f"{DATASET}: added {len(missing)} examples, {len(wanted) - len(missing)} already present")


if __name__ == "__main__":
    main()
