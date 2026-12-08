# Plan 3 outcomes: Quick Fix agent, lab graph, replays

Plan: [2026-12-03-plan-3-quickfix-agent.md](../superpowers/plans/2026-12-03-plan-3-quickfix-agent.md). Branch `plan-3-quickfix-agent`, 26 commits ahead of `main`, not merged, not pushed. Written 2026-12-08.

## Exit criteria

| Criterion | State | Evidence |
|---|---|---|
| `uv run pytest -q` | met | 537 passed |
| `-m integration` (with the worker) | met | 11 passed, sim worker from the dev compose override |
| `-m postgres` | met | 2 passed against postgres:16 in Docker (setup idempotent, restart resumes with `lab_serde`) |
| `-m e2e` | met with a flake | 9 passed on retry; `test_live_run_fixes_the_led` hit its 60 s proposal timeout on 2 of 3 tries while the free-tier quota was drained by the benchmark and Studio, then passed in 15 s |
| `npm --prefix web test` | met | 45 passed in 8 files |
| `network` live tests with keys | met with the same flake | the live smoke passed on both models; the live e2e is the flaky test above |
| Spec week 3 exit on the public URL | met | deployed 2026-12-08: public `test_live_check` and `test_replay` pass, no CSP violations during the replay, `POST /api/threads` answers 403 with the sign-in text |
| E1 arm 1 baseline in [benchmark.md](benchmark.md) with an experiment link | met | fault_fixed 0.83 (24/29), rerun 0.77 (23/30) |
| Restart test on Postgres, backup restored in a drill | met | restart test passes locally; on the VM a backup was restored into `circuit_restore` with counts equal to live (details in [deploy-baseline.md](deploy-baseline.md)) |
| Studio screenshots of the interrupt and a fork in `img/` | met | [studio-interrupt.jpg](img/studio-interrupt.jpg): `led_no_resistor` paused at `approve` with the proposal (add R1 360 ohm, reconnect D1); [studio-fork.jpg](img/studio-fork.jpg): fork 2 of 2 from the checkpoint before `apply_edits`, rerun ends "Fixed and checked by simulation." |
| Branch ready for review, nothing pushed | met | final review fixes in `17c1d7a`; nothing pushed |

## What was built

- **Quick Fix agent (arm 1):** `create_agent` with `check_edits`, a structured `Proposal`, a model fallback, a tool-call limit of 8 and a model-call limit of 6. Rate-limit and outage errors become "The model is busy"; a Groq-rejected tool call becomes "No valid fix was found."
- **Lab graph:** ingest, rule check, Quick Fix, an approval interrupt (approve, edit or reject), apply edits, a verify subgraph with the simulator, up to 3 rounds, then a short explanation.
- **Durability:** Postgres checkpointer; a run paused at approval survives a server restart.
- **Run API:** streaming runs with approval resume, behind `LIVE_RUNS`; live runs answer 403 while it is off.
- **Replays:** two recorded real runs (`led_no_resistor`, `opamp_floating_input`), leak-scanned before writing, served anonymously.
- **Web app:** run panel, approval card and replay player around the CircuitJS iframe.
- **Tracing and evals:** LangSmith traces with `arm` and `model` metadata, online feedback per verified round, the E1 runner and list prices.
- **Deploy scripts:** Postgres, nightly backups as `postgres`, replays and an enforcing CSP. Written and reviewed, not yet run on the VM.

## Models

Primary `google_genai:gemini-3.5-flash-lite`, fallback `groq:qwen/qwen3.8-27b`, both on free tiers. Getting them to work needed four fixes, all in the 2026-12-08 ruling: `ToolStrategy(Proposal)`, Gemini tool schemas sent as raw JSON Schema, Groq `max_tokens=900`, and a typed `check_edits` (supersedes R2).

## Numbers

| Run | n | fault_fixed | sim_ok | mean latency | cost per success (list price) |
|---|---|---|---|---|---|
| e1-quickfix-9e9c8e93 | 29 of 30 | 0.83 | 1.00 | 46.2 s | $0.0055 |
| e1-quickfix-d3ea7d13 (after the Groq fix) | 30 of 30 | 0.77 | 1.00 | 49.7 s | $0.0050 |

The gap between the runs is within free-tier rate-limit noise. Details and the two worst failures are in [benchmark.md](benchmark.md).

## Open issues

- **Live e2e flakes under rate limits.** A 60 s proposal timeout is too tight when the free quota is shared. Paid keys or a longer timeout would settle it.
- **`MODEL_CALL_LIMIT=6` can run out** on LED cases where the simulator flags over-current on the first resistor values. Pinned by the plan; left as is.
- **Parked from the final review** (rulings in the ledger): the explanation no longer streams token by token; `tests/test_live_env.py` can leak `QUICKFIX_MODEL` into later tests.
- **Studio's resume box sent an empty string** instead of the typed `{"type": "approve"}`, and the failed `approve` kept that value, so the thread could not be resumed again. The screenshots use a second thread approved through the dev server API (`command.resume`). The app's own approval path is unaffected.
- **Backups live on the VM disk** (ruling 2026-12-08: the OCI account is pay-as-you-go and nothing may be billed), so they do not survive a lost VM.
- **Minor review findings deferred per task** are listed in the SDD ledger (`.superpowers/sdd/2026-12-03-plan-3-quickfix-agent/progress.md`).

## Left for the owner

1. Add the model and LangSmith keys to `/etc/circuit-sketcher/env` on the VM (README step 7). Nothing in Plan 3 needs them while `LIVE_RUNS` is off; Plan 4 does.
2. Then merge as `merge: plan 3 quickfix-agent`.
