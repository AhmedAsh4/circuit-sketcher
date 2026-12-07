# Delivery line - one plan from spec to live site

Each plan runs the same five steps. A step starts only when the one before it passed its check.

| Step | Lives in | Output | Check |
|---|---|---|---|
| 1 Spec | `docs/superpowers/specs/` | the design doc; plans cite its sections | the owner approves it |
| 2 Plan | `docs/superpowers/plans/` | `YYYY-MM-DD-plan-N-<name>.md`: tasks, steps with `Expected:` lines, Review Focus, exit criteria | the owner approves it |
| 3 Execute | branch `plan-N-<name>`; ledger in `.superpowers/sdd/<plan>/progress.md` | one commit per task; judgment calls in `docs/rulings.md` | each task's tests, as the plan names them |
| 4 Review | the whole branch against the plan and spec | findings, then one fix pass (each fix a failing test first) | the plan's exit-criteria suites all pass |
| 5 Merge and deploy | `main`, then [deploy/](deploy/CONTEXT.md) | merge commit `merge: plan N <name>`; a release on the VM | the deploy's smoke check, then the live e2e |

## Inputs for each step
- Working (this plan): the plan file and its branch.
- Reference (every plan): the spec sections the plan header names, and [docs/rulings.md](docs/rulings.md).

Do NOT load: other plans in full (read only their exit criteria), `.remember/`, build output (`build/`, `web/dist/`, `web/public/circuitjs/`).

## Status
Read it from disk: plan files present, branches in `git branch`, merge commits in `git log main`, and the ledger's `Task N: complete` lines while a plan runs.

## Why the steps are not numbered folders
Breaks ICM invariant 3 on purpose. The superpowers tools write specs and plans to these fixed paths and key their ledgers by plan filename, and every plan cites the spec by path, so the steps keep their existing homes.
