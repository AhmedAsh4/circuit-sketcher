# docs - the reference shelf

One job: hold the reference every plan reads and the records it leaves. No code lives here.

| Path | Holds | Written by |
|---|---|---|
| `superpowers/specs/` | the design doc (one file); plans cite it by section | step 1 of the [delivery line](../CONTEXT.md) |
| `superpowers/plans/` | one plan per week, `YYYY-MM-DD-plan-N-<name>.md` | step 2 |
| [rulings.md](rulings.md) | the one decision log: every judgment call, dated, with what it costs if wrong | every step |
| `spikes/` | findings of throwaway experiments ([circuitjs-api.md](spikes/circuitjs-api.md), [photo-gate.md](spikes/photo-gate.md)) | the plan task that ran the spike |
| `verify/` | owner checks against outside services ([day1.md](verify/day1.md)) | Plan 1, then the owner |
| `design-notes/` | measured numbers ([deploy-baseline.md](design-notes/deploy-baseline.md), one column per deploy style; [benchmark.md](design-notes/benchmark.md), E1 results; [plan-3-outcomes.md](design-notes/plan-3-outcomes.md), exit criteria met or open) | the deploy task of each plan |

## Rules
- One home per fact. A decision goes in `rulings.md`; other files link to it.
- Plans are a record of what was agreed: do not rewrite a finished plan; add a ruling instead.
- Spike docs keep their reproduction recipe; the old spike page they use is `../spikes/circuitjs/index.html`.

Do NOT load: every plan at once. Read the current plan, and only the exit criteria of earlier ones.
