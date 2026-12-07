# Benchmark: E1, Quick Fix on injected faults

Numbers are pending the first run. They need the sim worker, `LANGSMITH_API_KEY`, the model keys and the chosen `QUICKFIX_MODEL` and `FALLBACK_MODEL`. Run `uv run python -m evals.run_quickfix`, then fill in the table below from the experiment.

## E1, arm 1 (Quick Fix), rule-faults dev split

| n | fault_fixed rate | rules_clean rate | sim_ok rate | mean edit_ops | mean rounds | mean latency | cost per success (list-price equivalent) | experiment link |
|---|---|---|---|---|---|---|---|---|
| pending | pending | pending | pending | pending | pending | pending | pending | pending |

The 2 worst failures and why: pending the first run.

Cost uses `evals/prices.py`, which has no entries until the models are chosen; a run with an unpriced model stops with a KeyError rather than reporting $0.
