# Circuit Sketcher - entry file

An interactive circuit lab: draw in CircuitJS, get rule issues from code and a bounded ngspice check, later an agent that proposes fixes. Work arrives as one plan at a time and leaves as a merged branch deployed to https://circuit-sketcher.duckdns.org.

## Where things live

| Folder | What it holds |
|---|---|
| [CONTEXT.md](CONTEXT.md) | the delivery line: spec, plan, execute, review, merge and deploy |
| [docs/](docs/CONTEXT.md) | spec, plans, decision log, spikes, verification notes, deploy baseline |
| [src/circuit_sketcher/](src/circuit_sketcher/CONTEXT.md) | core library and HTTP API (Python) |
| [web/](web/CONTEXT.md) | browser app around the CircuitJS iframe (React, Vite) |
| [sim-worker/](sim-worker/CONTEXT.md) | sandboxed ngspice service (Docker) |
| [evals/](evals/CONTEXT.md) | fault datasets, evaluators, model gates |
| [scripts/](scripts/CONTEXT.md) | build and capture tools for CircuitJS, fixtures, gallery |
| [tests/](tests/CONTEXT.md) | pytest suites and fixtures, by marker |
| [deploy/](deploy/CONTEXT.md) | VM bootstrap, deploy and rollback |
| `third_party/circuitjs/` | pinned CircuitJS ref, GPL notice, the one patch; never the source |

## Route by task

| If | Go to | Then stop at |
|---|---|---|
| starting or continuing a plan | [CONTEXT.md](CONTEXT.md) | the step's check |
| changing import, rules, check or API | [src/circuit_sketcher/](src/circuit_sketcher/CONTEXT.md) | `uv run pytest -q` |
| changing the browser app | [web/](web/CONTEXT.md) | `npm --prefix web test` |
| changing the simulator sandbox | [sim-worker/](sim-worker/CONTEXT.md) | `uv run pytest -m integration` |
| deploying or rolling back | [deploy/](deploy/CONTEXT.md) | the deploy's smoke check |
| why was X decided | [docs/rulings.md](docs/rulings.md) | the dated ruling |
| asked for status | `git branch`, `git log main`, plan files in `docs/superpowers/plans/` | report what exists |

## House rules

- No CircuitJS source and no upstream example circuits are committed.
- No em dashes in code comments, UI copy, issue messages or docs.
- Every judgment call goes in [docs/rulings.md](docs/rulings.md), dated.
- Nothing is pushed to GitHub unless the owner says so.
