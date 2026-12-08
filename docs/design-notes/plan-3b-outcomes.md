# Plan 3b outcomes: clean fix layout, harder gallery, bench UI

Plan: [2026-12-08-plan-3b-layout-gallery-bench-ui.md](../superpowers/plans/2026-12-08-plan-3b-layout-gallery-bench-ui.md). Branch `plan-3b-layout-gallery-ui`, 19 commits ahead of `main` before this commit, nothing pushed. Written 2026-12-08.

## Exit criteria

| Criterion | State | Evidence |
|---|---|---|
| `uv run pytest -q` | met | 771 passed, 32 deselected in 12.33 s |
| `-m integration` (with the worker) | met | 17 passed, 786 deselected in 15.00 s against `circuit-sketcher-sim-worker-1` on `127.0.0.1:8001` |
| `-m postgres` | met | 2 passed, 801 deselected in 1.67 s against `postgres:16` in Docker (`test_setup_idempotent`, `test_restart_resumes`) |
| `-m e2e` (non-network) | met | 10 passed, 793 deselected in 23.78 s (`test_circuitjs_build`, 5 `test_export_loads_in_circuitjs`, `test_live_check`, 3 `test_replay` cases including `led_overcurrent` and `npn_floating_base`) |
| `npm --prefix web test` | met | 100 passed in 15 files (`oxlint`: 0 errors, 2 pre-existing `sim.onanalyze` warnings; `vite build` clean) |
| Layout and round-trip invariants | met | Every fixture, gallery fix, 46 supported generated faults, template, and replay `canvas_update` has 0 diagonals, 0 overlapping parts, 0 wires through bodies, and matching round-trip nets; untouched fixtures reproduce wires and grounds verbatim (except `rail_5v.xml`, documented in [rulings.md](../rulings.md)) |
| Public URL bench and `led_overcurrent` proof | met | Deployed `f64ad7b` to `https://circuit-sketcher.duckdns.org`; 4 public e2e cases passed in 26.22 s; `led_overcurrent` replay shows `98.6 mA` before, `19.3 mA` after, `limit 20.0 mA`; `GET /api/config` is `{"live_runs":false}`; `POST /api/threads` is 403; 0 CSP violations, 0 page errors, 0 unexpected console errors (only the ruled upstream `service-worker.js` MIME error) |
| `sloplint --scope app` and finish review | met | Verbatim output: `sloplint: 0 FAIL, 0 WARN, 1 WAIVED across 19 file(s).` (`web/src/styles/base.css` `WAIVED 26b`); fresh-context Hallmark finish review returned `fix` with 9 findings, all 9 resolved; fresh-context whole-branch final review fixes committed in `f64ad7b` |
| Screenshots and outcomes committed, nothing pushed | met | 4 layout before/after PNGs and 3 bench PNGs in `img/`, outcomes committed, no remote configured and nothing pushed |

## What was built

- **Drawing preservation and geometry exclusion:** `Drawing` (`wires`, `grounds`) on `Circuit`, populated by `xml_import` and stripped from the agent prompt (`c.model_dump(mode="json", exclude={"layout", "drawing"})`).
- **Kept wiring and orthogonal routing (`route.py`):** unchanged wire nets and ground symbols are preserved and pruned of stubs; new connections route orthogonally (straight, L, Z) around `Blocked` posts, segments, and bodies, with a ground symbol placed per remaining ground group.
- **Neighbour placement (`place.py`):** added and displaced parts (including shared-post pin collisions) are placed on a 16 px local grid beside their connected neighbours, guarded by a strict routability pass (`connect_all(..., strict=True)`).
- **Offline replay re-render (`scripts/rerender_replays.py`):** replays are re-rendered from the gallery XML and recorded approved ops (`canvas_update` XML replaced; events, timings, and text untouched) and verified idempotent against frozen baselines.
- **Measurements and fix preview (`measure.py`, `api/app.py`):** `/api/check` returns finite ngspice measurements (LED current, resistor power, capacitor voltage, op-amp output) with ratings; `POST /api/preview` exports the edited circuit for a proposal without calling the sim or a model.
- **Five harder gallery circuits and replays:** added `led_overcurrent`, `two_led_branches`, `npn_floating_base`, `noninverting_lifted_ground`, and `led_no_ground`, with grouped `Starter` and `Harder` options in the picker.
- **Blueprint whiteprint bench UI:** self-hosted IBM Plex Sans, IBM Plex Mono, and Chakra Petch fonts, CircuitJS whiteprint skin (`circuitjs-skin.css`, `CJS_COLORS`), 48 px top bar, keylined inspector registers, run timeline (`RunTimeline.tsx`), live proposal preview with toggle and exact `Reject` restore (`useRun.ts`, `preview.ts`), `Checked by ngspice` proof strip (`ProofPanel.tsx`, `units.ts`, `strip.ts`), keyboard iframe focus ring (`useFrameFocus.ts`), and `stripSimState` live-attribute filtering for edit detection.

## Harder gallery circuits

All five new examples stayed in the gallery (0 dropped) and recorded live on the first try with `google_genai:gemini-3.5-flash-lite` and the real ngspice sim worker on 2026-12-08.

| id | Name in picker | State | Notes |
|---|---|---|---|
| `led_overcurrent` | LED with a resistor too small | kept, recorded | Static check clean; ngspice flags `OVER_RATING_CURRENT`; replay fixes R1 to 360 ohm (`98.6 mA` before, `19.3 mA` after, `limit 20.0 mA`) |
| `two_led_branches` | Two LEDs, one unprotected | kept, recorded | `LED_NO_RESISTOR` on D2 only; replay adds series resistor and reconnects D2 |
| `npn_floating_base` | Transistor switch with its base cut | kept, recorded | `FLOATING_NODE` on Q1 and R1; replay bridges the cut base path |
| `noninverting_lifted_ground` | Amplifier with its gain resistor lifted | kept, recorded | `FLOATING_NODE` on R2; replay reconnects R2 to ground |
| `led_no_ground` | LED circuit with two faults | kept, recorded | `NO_GROUND` and `LED_NO_RESISTOR`; replay fixes both in one round |

## Screenshots

Before and after layout (`led_no_resistor` and `opamp_floating_input` replays, `main` vs `plan-3b-layout-gallery-ui`):

- LED before: [layout-led-before.png](img/layout-led-before.png)
- LED after: [layout-led-after.png](img/layout-led-after.png)
- Op-amp before: [layout-opamp-before.png](img/layout-opamp-before.png)
- Op-amp after: [layout-opamp-after.png](img/layout-opamp-after.png)

Bench UI at `1440 x 900` (with real ngspice sim worker):

- Check register and flagged-parts snapshot (`LED with no resistor`): [bench-check.png](img/bench-check.png)
- Proposal preview on canvas and approval register (`LED with no resistor`): [bench-approval.png](img/bench-approval.png)
- `Checked by ngspice` proof strip (`LED with a resistor too small`): [bench-proof.png](img/bench-proof.png)

## Optional E1 rerun

Task 10 Step 2 (optional E1 arm 1 rerun on the dev split after hiding `layout` and `drawing` from the model prompt) was skipped to preserve free-tier model quota and deploy directly; the existing Plan 3 E1 baseline remains in [benchmark.md](benchmark.md).

## Open issues and deferred items

- **Approval card SI formatting (`opText.ts` vs `units.ts`):** `ApprovalCard` keeps Plan 3's `formatSi` (`ohm`, `uF`) until `units.ts` expands to `'F'` and `'H'` in Plan 4.
- **Same-net collinear wire overlap in `opamp_floating_input`:** `route.py` permits same-node collinear segments (`320 192 352 192` and `336 192 320 192`); nets match and CircuitJS renders cleanly, left as an optional router tidy pass.
- **Timeline `aria-live` announcements:** `RunPanel.tsx` wraps the whole `RunTimeline` in `aria-live="polite"`, left for Plan 4 a11y polish.
- **47 of 53 un-laid-out corpus circuits have negative coordinates on fresh layout:** gallery fixes remain in positive coordinates; un-laid-out corpus negative coordinates remain unverified in a browser.
- **Remaining per-task minor items** are logged in `.superpowers/sdd/2026-12-08-plan-3b-layout-gallery-bench-ui/progress.md` and `final-review.md`.
- **Verification gaps:** Hallmark external reference files (`review-finish.md`, `gates.md`, `blueprint.md`, `blueprint.jpg`) timed out in the subagent sandbox, so the finish review verified directly against workspace screenshots, source, and `constraints.md`; the whole-branch final reviewer inspected disk files without running commands, and all runtime suites were executed afterward on the branch.
