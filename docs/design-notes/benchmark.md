# Benchmark: E1, Quick Fix on injected faults

Run 2026-12-08 with `uv run python -m evals.run_quickfix`: `QUICKFIX_MODEL=google_genai:gemini-3.5-flash-lite`, `FALLBACK_MODEL=groq:qwen/qwen3.8-27b`, real sim worker, every interrupt approved, `max_concurrency=4`, both providers on their free tiers.

## E1, arm 1 (Quick Fix), rule-faults dev split

| n | fault_fixed rate | rules_clean rate | sim_ok rate | mean edit_ops | mean rounds | mean latency | cost per success (list-price equivalent) | experiment link |
|---|---|---|---|---|---|---|---|---|
| 29 of 30 | 0.83 (24/29) | 0.83 | 1.00 | 0.97 | 0.90 | 46.2 s (median 40.1 s) | $0.0055 | [e1-quickfix-9e9c8e93](https://smith.langchain.com/o/8940dda6-429e-422a-9588-e32b7c9988f9/datasets/22ab01a7-a955-478e-a626-23e7dffdb155/compare?selectedSessions=b3c68784-b666-4bd7-a1a1-5ad47f378c91) |
| 30 of 30 (rerun after the fix below) | 0.77 (23/30) | 0.77 | 1.00 | 0.87 | 0.90 | 49.7 s (median 39.1 s) | $0.0050 | [e1-quickfix-d3ea7d13](https://smith.langchain.com/o/8940dda6-429e-422a-9588-e32b7c9988f9/datasets/22ab01a7-a955-478e-a626-23e7dffdb155/compare?selectedSessions=858434d7-fbef-4a31-be3d-5ca575985722) |

Rerun 2026-12-08, same settings, after a Groq-rejected tool call became "no proposal": no run errored. Outcomes: 20 fixed and checked by simulation, 3 nothing to fix, 6 no valid fix, 1 model busy; $0.114 list price for the split. It ran alongside Studio on the same free-tier quota, and the slow tail grew (p90 107 s, worst 212 s), so the drop from 24 to 23 fixed is within rate-limit noise, not a measured regression.

In the first run, n is 29 because one run raised instead of returning (see below); it has no scores. Outcomes over all 30: 21 fixed and checked by simulation, 3 nothing to fix, 4 no valid fix, 1 model busy, 1 error. Cost is the list price of the tokens used (`evals/prices.py`, paid Standard tier), $0.132 for the whole split; the run itself cost nothing on the free tiers.

The 2 worst failures and why:

- A NO_GROUND circuit errored out of the run. Gemini returned 429 (free-tier rate limit, four runs in parallel), the fallback took over, and Groq rejected qwen's final `Proposal` tool call with a 400 ("parameters for tool Proposal did not match schema: missing properties: 'ops'"). A 400 is not a busy error, so it propagated instead of ending as "No valid fix was found."
- An LED circuit ended "No valid fix was found." after 7 model calls. With the simulator in `check_edits`, each candidate resistor also had to clear OVER_RATING_CURRENT (0.0203 A, then 0.021 A against a 0.02 A limit), and the agent reached a clean check on its last allowed call, leaving none for the answer (`MODEL_CALL_LIMIT=6`).

Free-tier limits shaped the slow tail: the three NO_GROUND failures took 72 to 85 s each through Gemini 429 and 503 retries and a Groq 429, one of them ending as "The model is busy". A rerun with `max_concurrency=1` or paid keys would separate model quality from rate limiting.
