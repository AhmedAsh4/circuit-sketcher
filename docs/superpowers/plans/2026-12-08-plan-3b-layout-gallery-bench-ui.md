# Plan 3b: Clean Fix Layout, Harder Gallery, Bench UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An AI fix lands in the drawing the way an engineer would draw it: the new part beside the parts it connects, straight wires, the rest of the drawing untouched. The gallery gains five harder circuits with recorded replays. The app becomes a designed bench whose one memorable thing is the proof: the measured values before and after the fix, against the part's limit.

**Why now:** v1 goes on LinkedIn after Plan 4's sign-in, but the screenshots people see come from this screen. Today a fixed LED circuit gets a resistor parked far below the drawing and a wire running corner to corner across it.

**Architecture:**
- The importer keeps the drawing it reads (wire and ground boxes) in a new `Circuit.drawing` field. The model never sees it.
- The exporter reuses every kept wire that still joins one node, places new or displaced parts by a small grid search beside their neighbours, and joins what is left with horizontal and vertical wires. Ground gets a symbol per group instead of long wires.
- Recorded replays are re-rendered offline with the new exporter: same recorded ops, new drawing, no model calls.
- `/api/check` returns measurements (LED current, resistor power, capacitor voltage, op-amp output) so the UI can show proof. `/api/preview` returns the drawing a proposal would produce, so the user sees the fix before approving it.
- The web app is rebuilt as an app screen in Hallmark's Blueprint theme, whiteprint sheet, with CircuitJS set to a white background so the canvas and the sheet are one surface.

**Tech Stack:** as Plan 3, plus `@fontsource/ibm-plex-sans`, `@fontsource/ibm-plex-mono`, `@fontsource/chakra-petch` (OFL, self-hosted, so the enforcing CSP's `font-src 'self'` holds). Hallmark's `theme.mjs` and `sloplint.mjs` from `~/.claude/skills/hallmark/scripts/`.

**Spec:** `docs/superpowers/specs/2026-12-01-circuit-sketcher-design.md`: sections 5, 6, 9, 13 and the risk row "Auto-layout of agent-added parts looks bad in CircuitJS". Plan 1, 2 and 3 Global Constraints still apply. Plan 4 keeps its number and scope (auth, quotas, live runs).

---

## Diagnosis: why the AI fixes look bad

Read against `src/circuit_sketcher/circuitjs/xml_export.py` and the two screenshots (LED, op-amp).

1. **New parts go to a grid below the drawing.** `_place` gives any part without a layout box a slot at `(96 + 128k, max_y + 128)`. The added R1 in the LED fix lands bottom left, far from D1 and V1.
2. **Every wire is thrown away and redrawn.** The importer merges wires into nodes by union-find and keeps no geometry. The exporter then chains each node's posts in `(x, y)` sort order with one straight segment per pair, diagonals allowed. So even untouched nodes get rewired, and a node whose posts sit at opposite corners gets one wire straight across the drawing. That is the corner-to-corner wire in the LED screenshot.
3. **Ground is one chain.** All ground posts are chained into one long wire with a single symbol, instead of a symbol per group.
4. **A reconnected pin can crash export.** `ReconnectPin` keeps the pin's post where it was. If that post touches another part's post directly (no wire between), the old and new nodes share a point and `export_circuitjs` raises `layout puts nodes ... on the same point`. Rare in the gallery, real in user drawings.
5. **Replays freeze the old drawing.** `replays/*.json` hold the exporter's XML in each `canvas_update`, so the public site stays ugly until they are regenerated.

A side finding: `agents/quickfix.py:62` sends `c.model_dump()` to the model, so the layout boxes already reach the prompt. They cost tokens and invite geometry edits. Task 1 drops them.

---

## Design: audit, direction, picks (the gate)

Unslop asks for the direction to be confirmed before any pass, and Hallmark gives one redirect window at the Picks block. **Approving this plan is that confirmation.** Approved by the owner on 2026-12-08 (whiteprint sheet, red pencil for errors only, the proof strip as the signature). Change any line here before Task 7 starts, not after.

### Unslop audit of the current screen

Not glow-and-gradient slop. It is an unstyled default, which reads as unfinished. Signs, each with where it lives:

- Type: `system-ui` that nobody chose, `h1` at 1.2rem, no scale (`app.css:2`, `:5`).
- Color: eleven literal hexes with no ramp (`#b00`, `#8a5a00`, `#176c2e`, `#0645ad`, `#eef3ff`, `#f6f6f6`, `#555`, `#999`, `#ddd`, `#000`, `#fff`), browser-blue About link (`app.css:9`).
- Spacing: off-grid steps 0.2, 0.3, 0.4, 1.2rem (6.4px and friends) across `.badge`, `.approval`, `.issues`.
- The heaviest object on screen is a black snapshot thumbnail (`.snapshot { background: #000 }`) in a white sidebar.
- Two visual languages: CircuitJS's black canvas, grey menubar and its own right panel (Reset, Run/Stop, three speed sliders) beside our sidebar. Two sidebars.
- The run is a numbered console log of node names; the graph, the thing worth showing, reads as debug output (`RunPanel.tsx`).
- The approval card is a grey box with three equal browser buttons; the user approves a fix they cannot see.
- Issues are bullet points coloured by severity alone.
- No focus-visible, hover, loading or empty states anywhere.
- The example picker is a bare select of four with no sense of difficulty.
- Copy is fine: no emoji, no hype. Kept.

Verdict: full process (all nine passes), since there is no system to polish.

### Direction

- **Product.** A public bench where you draw a circuit, see what is wrong, and approve a fix that ngspice proves.
- **Character.** Exact, patient, drafted.
- **World.** An engineer's whiteprint drawing set: prussian ink on a pale sheet, red pencil for mark-ups, every value written with its unit.
- **Moments.** (1) The drawing itself, ink on the sheet with CircuitJS's live voltage colours. (2) The proof: measured values before and after the fix on dimension strings, against the part's limit.
- **Signature.** The dimension string: a hairline with a 45 degree tick at each end and the limit, carrying a real measured value with its unit. It appears in the proof and nowhere else.

### Picks

```markdown
**Hallmark · v2.0.0**

- **Screen** · the bench: CircuitJS canvas left, inspector right (Check, Fix, Run, Proposed fix, Proof) · states: loading, empty, error, full · scope: app
- **Theme** · Blueprint, dealt 2/3 (seed circuit-sketcher-draw-circuit-1a42·d0e0b6e2·2026-12-08·r0), whiteprint sheet, plus brownline's red pencil for errors and flags only · clears Ultraviolet (violet reads as AI slop, no link to circuits) and Dose (pharmacy)
- **Chrome** · 48px top bar: wordmark, example select grouped Starter and Harder, run mode, About · no nav sidebar (two destinations)
- **Signature** · the proof strip, dimension strings of real ngspice values against limits
- **Type** · IBM Plex Sans 400/500 for the interface, IBM Plex Mono 500 for part ids and values, Chakra Petch 600 for the wordmark and panel titles only · app scale, ratio 1.2
- **Material** · real: the gallery circuits, recorded replays of real runs, ngspice values · pictures: the live drawing, the flagged-parts snapshot · absent: users, metrics, quotes, logos
- **Sweep** · run after build
```

Why whiteprint, not the default cyanotype: Unslop keeps app surfaces neutral ("a background that reads as blue has gone too far"), Blueprint's cyanotype forbids a second colour but errors need red, and CircuitJS has a `whiteBackground` option that makes the canvas the same sheet.

### Tokens beyond the theme file

Whiteprint from `references/themes/blueprint.md`, plus:

```css
--color-paper:   oklch(97.5% 0.006 240);  /* sheet */
--color-paper-2: oklch(95.5% 0.008 240);  /* inspector, top bar */
--color-paper-3: oklch(93% 0.010 242);    /* active row, input */
--color-ink:     oklch(35% 0.105 256);    /* text, rules, primary fill, focus */
--color-ink-2:   oklch(45% 0.085 256);    /* secondary text */
--color-muted:   oklch(52% 0.07 255);     /* meta, captions */
--color-rule:    oklch(35% 0.105 256 / 0.85);
--color-rule-2:  oklch(35% 0.105 256 / 0.16);
--color-pencil:  oklch(45% 0.19 28);      /* errors, flagged parts, the "before" value */
--radius-card: 0; --radius-pill: 0;       /* no rounded corner anywhere */
```

---

## Global Constraints

- **The model never sees geometry.** `layout` and `drawing` are excluded from the agent payload. Placement and routing are deterministic code.
- **Export must never merge or split nodes.** For every circuit the tests build, `import_circuitjs(export_circuitjs(c))` has the same nets as `c` (same nodes up to renaming, same pins on each). This test decides how CircuitJS joins wires, not anyone's memory.
- **Untouched geometry is reproduced exactly.** An imported circuit with no edits exports with the same set of wire and ground boxes it came in with.
- **Replays stay real runs.** Re-rendering replaces only `canvas_update` XML, computed from the recorded approved ops. Events, timings, text and decisions are untouched. Any new example is recorded live by the owner with keys; a recording that fails twice drops that example rather than faking it.
- **No fix is shown as working without a simulation behind it** (spec anti-goal), and the proof shows only values ngspice returned. No invented number appears anywhere in the UI.
- **Fonts are self-hosted.** No request to fonts.googleapis.com or any third party. The CSP in `deploy/Caddyfile` does not change.
- **Live runs stay off on the public URL** until Plan 4.
- The existing accessible names stay: region `Agent run`, region `Proposed fix`, the `status` overlay, buttons `Fix it`, `Approve`, `Approve with my values`, `Reject`. Tests that change are listed in their task.
- Hallmark's Floor binds the web build (tokens for every colour and font, no `transition: all`, focus-visible on every control, reduced-motion fallbacks, no tracked-caps labels, no rounded corners per the theme).
- No em dashes in code comments, UI copy, messages or docs. Nothing pushed to GitHub. $0: free tiers only.

## Review Focus

1. **Node merges in routing.** An L or Z route that passes through a foreign post, overlaps a foreign wire collinearly, or ends on a foreign wire's interior can join two nodes in CircuitJS. The round-trip nets test over the 50 generated faults, the fixtures and the gallery fixes must pass. Pinned in Tasks 2 and 3.
2. **The shared-post crash.** A reconnected pin whose post touches a foreign node's post must make its part re-placed, never raise. Pinned in Task 3.
3. **Plan 2 round trips.** Keeping wires must not change what the importer returns for nets, IDs or hidden parts. All Plan 2 import and export tests pass unchanged. Pinned in Task 1.
4. **Replays.** The re-render is idempotent, passes the leak scan and `require_fixed`, and each new `canvas_update` equals what `/api/preview` returns for the same ops. Pinned in Tasks 4 and 5.
5. **The canvas preview restores exactly.** After `Reject`, `sim.exportCircuit()` equals the export taken before the preview, so the "user edited the drawing" check and the check loop behave as before. A preview also starts from the run's own XML, so recorded part IDs still match. Pinned in Task 8b.

---

### Task 0: Branch and spec

**Files:**
- Modify: `docs/superpowers/specs/2026-12-01-circuit-sketcher-design.md`
- Create: this plan (already written)

- [ ] **Step 1:** `git checkout -b plan-3b-layout-gallery-ui main`
- [ ] **Step 2: Spec edits.**
  - Section 13: add a row after week 3: `3b | Fix layout (kept wires, neighbour placement, orthogonal routes), 5 harder gallery circuits with replays, bench UI (Blueprint whiteprint), proof of each fix | A fixed gallery circuit has no diagonal wire and its new part sits beside its neighbours; the proof shows ngspice values before and after`.
  - Risk row "Auto-layout of agent-added parts looks bad in CircuitJS": mitigation becomes `Kept wires plus neighbour placement and orthogonal routes (plan 3b); round-trip nets test on every export`.
  - Section 6: add `drawing` (wire and ground boxes kept from the import, never shown to the model) beside `layout`.
- [ ] **Step 3: Commit** `git add -A && git commit -m "docs: plan 3b, fix layout, harder gallery and bench UI"`

---

### Task 1: Keep the drawing on import, hide geometry from the model

**Files:**
- Modify:
  - `src/circuit_sketcher/circuit/schema.py`
  - `src/circuit_sketcher/circuitjs/xml_import.py`
  - `src/circuit_sketcher/agents/quickfix.py`
  - `src/circuit_sketcher/graph/graph.py` (only if `lab_serde` lists allowed types)
- Create: `tests/layout_metrics.py` (test helpers)
- Test: `tests/test_xml_import.py`, `tests/test_quickfix.py`

**Interfaces:**
- `class Drawing(_Model): wires: tuple[Box, ...] = (); grounds: tuple[Box, ...] = ()`
- `Circuit.drawing: Drawing = Field(default_factory=Drawing)`. Default empty, so every existing JSON, dataset and checkpoint still validates.
- The importer appends the box of every `w` element to `drawing.wires` and of every `g` element to `drawing.grounds`, in document order.
- The agent payload is `c.model_dump(mode="json", exclude={"layout", "drawing"})`.
- `tests/layout_metrics.py`:
  - `wire_boxes(xml) -> list[Box]`, `ground_boxes(xml) -> list[Box]`
  - `diagonals(xml) -> list[Box]` (wires with `x1 != x2 and y1 != y2`)
  - `overlapping_parts(xml) -> list[tuple[str, str]]` (part bodies whose interiors intersect; a body is shrunk by 8 px at each post end, so parts that meet at a shared post, the normal series case, never count)
  - `wires_through_bodies(xml) -> list[Box]`
  - `same_nets(a: Circuit, b: Circuit) -> bool` (equal as sets of frozensets of `(id, pin)` per node, ground kept as ground)

- [ ] **Step 1: Write the failing tests.**
  - Every XML in `tests/fixtures/circuitjs/` and `web/src/gallery/` imports with `len(drawing.wires)` equal to its count of `w` elements and `len(drawing.grounds)` equal to its count of `g` elements.
  - A circuit dumped with `model_dump()` and validated again keeps `drawing`.
  - Across a full scripted lab run on `led_no_resistor` (proposal, `check_edits` call, answer), no message the `ScriptedChatModel` receives contains a `"layout"` or `"drawing"` key, tool results included.
  - All existing import tests still pass (nets, IDs, hidden parts unchanged).
- [ ] **Step 2: Run** `uv run pytest tests/test_xml_import.py tests/test_quickfix.py -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** If `lab_serde()` holds an allowlist of model classes, add `Drawing`; `uv run pytest -m postgres` (Docker postgres:16) catches a miss.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "feat: keep the drawn wires and grounds on import, keep geometry out of the prompt"`

---

### Task 2: Reuse kept wires, route the rest orthogonally

**Files:**
- Create: `src/circuit_sketcher/circuitjs/route.py`
- Modify: `src/circuit_sketcher/circuitjs/xml_export.py` (wire and ground emission only; placement stays as is until Task 3)
- Test: `tests/test_route.py`, `tests/test_layout.py`

**Interfaces** (`route.py`, all pure functions on integer points):
- `Point = tuple[int, int]`
- `kept(drawing: Drawing, post_node: dict[Point, str]) -> tuple[list[Box], list[Box]]`
  - Wire nets are wires joined by shared endpoints.
  - A net is kept when every component post it touches belongs to one node of the edited circuit. A net touching posts of two nodes (a reconnect broke it) or no post at all (its part was removed) is dropped whole.
  - Then dead-end stubs are pruned: repeatedly drop a kept wire whose endpoint is on no post and no other kept wire.
  - A ground box is kept when its post is a ground post or lies on a kept ground net.
- `class Blocked`: foreign points (posts and kept wire endpoints of other nodes), foreign segments, part bodies (two-pin: the segment between its posts; multi-pin: the box from `geometry.posts`, inflated by 8 px). `Blocked.allows(segment, node) -> bool` is false when the segment passes through a foreign point, overlaps a foreign segment collinearly, touches a foreign segment's interior with its own endpoint, or enters a part body anywhere but at that part's own posts on `node`.
- `connect(groups: list[set[Point]], node: str, blocked: Blocked) -> list[Box]`
  - Prim over groups by the smallest Manhattan distance between any two points of different groups.
  - Each link tries, in order: the straight segment when aligned; the two L shapes; Z shapes with the middle leg offset 16 to 128 px in steps of 16, both axes; the first legal one wins. Each new segment becomes blocked for later nodes.
  - Last resort, a straight diagonal with `# ponytail: diagonal fallback, add a grid router (A*) if the corpus test ever hits it`. The corpus test fails if it does.
- Ground: ground posts are grouped by kept nets. Each group without a kept ground box gets a `g` at its lowest, then leftmost, post, pointing down 32 px, else right, left, up, the first direction `Blocked` allows. Ground groups are never wired to each other.
- CircuitJS joins wires and posts at endpoints only. A post on the interior of a wire, even a same-node wire, is not connected and counts as blocked; the round-trip test holds this.
- `export_circuitjs` order of work, final after Task 3 (in this task step 2 is the old `_place`):
  1. `kept`, from the posts of parts that keep their boxes;
  2. place new and displaced parts, with kept points as targets and obstacles;
  3. rebuild the post-to-node map with every part placed;
  4. `connect` per node, in sorted node order;
  5. grounds.

- [ ] **Step 1: Write the failing tests.**
  - `test_route.py`, unit cases on small point sets: an aligned pair gives one segment; a blocked L takes the other bend; both Ls blocked gives a Z; a net touching two nodes is dropped; a stub left by a removed part is pruned; a route never passes through a foreign post.
  - `test_layout.py`:
    - **Exact reproduction:** for every fixture and gallery XML, the set of wire boxes and ground boxes of `export_circuitjs(import_circuitjs(xml))` equals the input's.
    - **LED fix, wiring only:** apply the ops recorded in `replays/led_no_resistor.json` to the imported gallery circuit. The exported wires that touch only unchanged nodes equal the original ones, and `diagonals` is empty for every wire not touching the new part (placement is Task 3).
    - **Round trip:** `same_nets(c, import_circuitjs(export_circuitjs(c)))` for every case above.
- [ ] **Step 2: Run** `uv run pytest tests/test_route.py tests/test_layout.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass, Plan 2's export tests included. A Plan 2 test that asserted the old `(x, y)` chain order is updated to assert nets and orthogonality instead; list each such test in the commit body.
- [ ] **Step 5: Commit** `git commit -am "feat: export reuses the drawn wires and routes new connections orthogonally"`

---

### Task 3: Place new and displaced parts beside their neighbours

**Files:**
- Create: `src/circuit_sketcher/circuitjs/place.py`
- Modify: `src/circuit_sketcher/circuitjs/xml_export.py` (`_place` replaced)
- Test: `tests/test_place.py`, `tests/test_layout.py`

**Interfaces:**
- `place(c: Circuit, drawn: list[Component]) -> dict[str, Box]`
  - Parts with a layout box keep it, except a **displaced** part: one with a reconnected pin whose post now coincides with a post or kept-wire point of a different node. Its box is dropped and it is placed again (fixes diagnosis item 4).
  - Unplaced parts are placed one at a time, most already-placed neighbours first, ties by component order. A part with no placed neighbour and nothing on the sheet goes to `(96, 96)`; with nothing placed nearby, to the first free slot right of the drawing's bounding box.
  - Candidates: every 16 px grid point in the bounding box of the part's neighbour points (posts and kept wire points of the nodes its pins use), expanded by 128 px; two-pin parts in 4 orientations (vertical or horizontal, either pin first), at the length most common among drawn two-pin parts (else 128); multi-pin parts as drawn by the existing `geometry.posts` convention.
  - Cost of a candidate: for each pin, the Manhattan distance from its post to the nearest point of its node, plus 16 when that pair is not axis-aligned. A post landing exactly on a same-node post or kept-wire endpoint costs 0: that is the ideal series insert. Infinite when a post lands on a foreign point or on any wire's interior, or the body's interior (shrunk by 8 px at each post end, as in `overlapping_parts`) crosses another body or a kept wire. Lowest cost wins; ties by smaller y, then x, then orientation order. Fully deterministic.
  - `# ponytail: exhaustive search over a local window, about 4k candidates a part; index the obstacles if export of a 400-element circuit exceeds 200 ms`.

- [ ] **Step 1: Write the failing tests.**
  - **LED fix** (`replays/led_no_resistor.json` ops on the gallery circuit): no diagonals; no overlapping parts; no wire through a body; at most one new wire crosses an existing wire; nets round trip. R1 lands where the dropped top wire was: its posts are exactly V1's `+` post (96, 96) and D1's anode post (224, 96), in either pin order.
  - **Op-amp fix** (`replays/opamp_floating_input.json` ops): the same checks, the new part within 128 px of U1's inverting input post.
  - **Shared post:** a hand-built XML where V1's `+` post and D1's anode share a point with no wire. Apply `add R1 between vcc and n1, reconnect D1.a to n1`. Export does not raise, D1 is re-placed, nets round trip.
  - **Corpus:** for all 50 circuits from `generate_faults(50, seed=7)` (no layout at all) and each template in `evals.templates.TEMPLATES`: no diagonals, no overlaps, nets round trip, drawing bounding box at most 1024 x 768, export under 200 ms each.
  - **Unchanged circuits:** every fixture and gallery XML still reproduces exactly (Task 2's test, unchanged).
- [ ] **Step 2: Run** `uv run pytest tests/test_place.py tests/test_layout.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Look at it.** With `npm --prefix web run dev` and the API up, load `LED with no resistor`, click `Fix it`, and screenshot the result into `docs/design-notes/img/layout-led-after.png`; the owner's 2026-12-08 screenshots are the before shots (`layout-led-before.png`, `layout-opamp-before.png`). Same for the op-amp.
- [ ] **Step 6: Commit** `git commit -am "feat: place agent-added parts beside their neighbours, re-place displaced parts"`

---

### Task 4: Re-render the recorded replays offline

**Files:**
- Create: `scripts/rerender_replays.py`, `tests/fixtures/replays/<id>.events.json` (frozen copies of the original events with `canvas_update` data removed)
- Modify: `replays/led_no_resistor.json`, `replays/opamp_floating_input.json`
- Test: `tests/test_replays.py`

**Interfaces:**
- `rerender(replay: dict, gallery_xml: str) -> dict`
  - Starts from `import_circuitjs(gallery_xml)`.
  - Walks the events in order: remembers the ops of the latest `approval` proposal; on `decision`, the pending ops are the proposal's for `approve`, the decision's own for `edit`, none for `reject`; on `canvas_update`, applies the pending ops with `apply_edits` and replaces `data.circuitjs` with `export_circuitjs` of the result.
  - Changes nothing else. Raises if an op fails to apply (the recording and the code disagree; stop and look).
- `main()` re-renders every file under `replays/`, then runs `require_clean` and `require_fixed` from `record_replay.py` on each before writing.

- [ ] **Step 1: Write the failing tests.**
  - Every `canvas_update` in every committed replay: no diagonals, no overlaps, nets round trip.
  - Re-rendering a committed replay returns it unchanged (idempotent).
  - Every non-`canvas_update` event equals the frozen copy in `tests/fixtures/replays/`.
- [ ] **Step 2: Run** `uv run pytest tests/test_replays.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement and run** `uv run python -m scripts.rerender_replays`. Read the diff: only `circuitjs` strings change.
- [ ] **Step 4: Run** `uv run pytest -q` and `uv run pytest -m e2e tests/e2e/test_replay.py -v`. Expected: all pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "chore: re-render the recorded replays with the new export, same recorded ops"`

---

### Task 5: Measurements in /api/check, /api/preview for proposals

**Files:**
- Create: `src/circuit_sketcher/circuit/measure.py`
- Modify:
  - `src/circuit_sketcher/circuit/rules.py` (`_rating_issues` reads measurements)
  - `src/circuit_sketcher/check.py` (`CheckResult.measurements`)
  - `src/circuit_sketcher/api/app.py`
- Test: `tests/test_measure.py`, `tests/test_api.py`

**Interfaces:**
- `class Measurement(BaseModel): component: Id; quantity: Literal["current", "power", "voltage"]; value: float; unit: Literal["A", "W", "V"]; limit: float | None`
- `measure(c: Circuit, op: dict[str, float] | None) -> list[Measurement]`, empty when `op` is None:
  - each LED: current from `@d_<id>[id]`, limit `if_max`;
  - each resistor: power `(va - vb)^2 / r`, limit `rating.power_w` or None;
  - each capacitor: voltage across, limit `rating.voltage_v` or None;
  - each op-amp: output node voltage, no limit.
- `_rating_issues` builds its issues from `measure`; messages and thresholds unchanged.
- `/api/check` response gains `measurements` (empty when the simulator is off).
- `POST /api/preview` with `{"circuitjs": str, "ops": [EditOp]}`:
  - same size limits as `/api/check`, same rate limiter, untraced, anonymous;
  - 200 `{"circuitjs": <exported XML of the edited circuit>}`;
  - 422 `{"detail": <EditError reason>}` when an op fails; 400 for XML the importer rejects.

- [ ] **Step 1: Write the failing tests.**
  - `measure` on `led_circuit` with `tests/fixtures/led_op.raw` parsed: one LED current with limit 0.02, one resistor power with limit None.
  - Every existing rating-rule test passes unchanged.
  - `/api/check` on the LED gallery XML (with the `ok_sim` fake op) returns the LED measurement.
  - `/api/preview` with each replay's approved ops on the gallery XML returns exactly that replay's `canvas_update` XML.
  - A preview with `reconnect_pin` on an unknown part answers 422 with the reason; an oversize body answers 413 like `/api/check`.
- [ ] **Step 2: Run** `uv run pytest tests/test_measure.py tests/test_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "feat: measurements in the check response, preview of a proposal's drawing"`

---

### Task 6: Five harder gallery circuits and their replays

All five use only exportable kinds (resistor, LED, DC source, NPN, op-amp) and faults today's rules detect, mixing the four fix types: series insert, value change, reconnect, and a two-round fix.

| id | Name in the picker | Circuit | Expected issues | A fix that works |
|---|---|---|---|---|
| `led_overcurrent` | LED with a resistor too small | 9 V, R1 68 ohm, red LED (if_max 20 mA) | OVER_RATING_CURRENT on D1 (needs the simulator) | `set_param R1 r` to 390 to 470 ohm |
| `two_led_branches` | Two LEDs, one unprotected | 9 V; D1 behind R1 470 ohm; D2 straight across V1 | LED_NO_RESISTOR on D2 only | add R2 in series with D2, reconnect D2's anode |
| `npn_floating_base` | Transistor switch with its base cut | 5 V supply, LED and R2 330 ohm in Q1's collector, 5 V control V2, R1 1k whose far end is cut from Q1's base | FLOATING_NODE on R1's free end and on Q1's base | reconnect R1.b to Q1's base node |
| `noninverting_lifted_ground` | Amplifier with its gain resistor lifted | non-inverting amp, +/-12 V rails, 0.2 V input, R1 10k feedback, R2 1k from the inverting input to a cut node | FLOATING_NODE on R2's free end | reconnect R2.b to node 0 |
| `led_no_ground` | LED circuit with two faults | 9 V, LED straight across the source, no ground anywhere | NO_GROUND and LED_NO_RESISTOR | add a ground and a series resistor, one or two rounds |

**Files:**
- Modify: `scripts/build_gallery.py`, `web/src/gallery/index.ts`
- Create: `web/src/gallery/<id>.xml` (written by the script), `replays/<id>.json` (recorded)
- Test: `tests/test_gallery.py`

**Interfaces:**
- `build_gallery.py`: each new circuit hand-laid with `_laid_out`. BJT posts come from `tests/fixtures/circuitjs/pins/` the way the op-amp's do.
- `index.ts`: `Example = { id, name, level: 'starter' | 'harder', xml }`. The four current examples are `starter`.
- The table's "expected issues" and "a fix that works" columns live in `tests/test_gallery.py` as data.

- [ ] **Step 1: Write the failing tests.**
  - Each new XML imports, and `check_circuit(sim=None)` gives exactly the table's topology codes.
  - Marker `integration` (with the sim worker): `led_overcurrent` gives OVER_RATING_CURRENT; after the table's fix, every example has no error, and its export passes the layout checks of Task 3.
  - Every gallery id with an error issue has a replay file, or is listed in `tests/test_gallery.py::NO_REPLAY` with a one-line reason.
- [ ] **Step 2: Run** `uv run pytest tests/test_gallery.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the circuits, run `uv run python -m scripts.build_gallery`, and open each in the dev server: it draws, the check shows the table's issues. The script rewrites the four starter XMLs too (the new router draws their wires), so then run `uv run python -m scripts.rerender_replays` and `uv run pytest tests/test_replays.py tests/test_api.py -v` again: the replays and the preview test start from the gallery XML.
- [ ] **Step 4: Record (owner step, needs keys and the sim worker).** `uv run python scripts/record_replay.py <id>` for each new id, one at a time with a minute between them (free-tier limits). A recording that fails twice goes to `NO_REPLAY` and stays out of the picker; say so in the outcomes doc. Read each file before committing: no keys, no local paths, nothing personal.
- [ ] **Step 5: Run** `uv run pytest -q` and `uv run pytest -m integration tests/test_gallery.py -v`. Expected: all pass.
- [ ] **Step 6: Commit** `git add -A && git commit -m "feat: five harder gallery circuits with recorded replays"`

---

### Task 7: Tokens, fonts and a whiteprint canvas

**Files:**
- Create: `web/src/styles/tokens.css`, `web/src/styles/base.css` (from the scaffold), `web/public/circuitjs-skin.css`
- Modify: `web/src/app.css`, `web/src/main.tsx`, `web/src/App.tsx` (iframe URL), `web/src/circuitjs.ts`, `web/src/markers.ts`, `web/src/About.tsx`, `web/package.json`
- Test: `web/src/circuitjs.test.ts`, `web/src/markers.test.ts`

**Interfaces:**
- Scaffold: `node ~/.claude/skills/hallmark/scripts/theme.mjs scaffold blueprint --scope app --dealt "2/3, seed circuit-sketcher-draw-circuit-1a42·d0e0b6e2·2026-12-08·r0"`, output moved to `web/src/styles/`, then the whiteprint values and the extra tokens from the Design section. Line 1 of `app.css` is the filled Hallmark stamp, then the critique line.
- Fonts: `@fontsource/ibm-plex-sans` 400 and 500, `@fontsource/ibm-plex-mono` 500, `@fontsource/chakra-petch` 600, latin subsets only, imported in `main.tsx`. `About.tsx` adds the three OFL notices.
- CircuitJS URL: `?cct=&whiteBackground=true&hideSidebar=true&neutralColor=…&positiveColor=…&negativeColor=…&selectColor=…&currentColor=…` (`neutralColor` is what turns the near-0 V wires to ink; without it they stay CircuitJS grey), values from the tokens converted to hex once in `circuitjs.ts` (`CJS_COLORS`), URL-encoded. The options exist in the pinned source (`build/circuitjs-src/ts/UIManager.ts`, `QueryParameters` in `init`); first check the colour format `setColors` accepts. A format it rejects falls back to its defaults silently, so the browser check below looks at the canvas, not the URL.
- `skinCircuitJS(iframe)`: adds `<link rel="stylesheet" href="/circuitjs-skin.css">` to the iframe's head after `waitForSim`. The skin changes only fonts, colours and borders of the menubar, menus and toolbar, never sizes or positions (CircuitJS lays out by pixel constants such as `MENUBARHEIGHT`).
- `markers.ts`: markers carry `class="flag"`, coloured `--color-pencil` by the stylesheet; the snapshot's black background goes.

- [ ] **Step 1: Write the failing tests.** `circuitjs.test.ts`: the iframe URL carries `whiteBackground=true` and `hideSidebar=true`; `skinCircuitJS` appends one link, idempotently. `markers.test.ts`: markers have class `flag` and no inline colour.
- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Check in a browser.** Dev server, built-in browser: the canvas is the sheet colour with ink-coloured wires, no CircuitJS right panel, menus in Plex Sans; no request leaves localhost (network panel); no console CSP error with the production CSP pasted into a `<meta>` for this one check, then removed.
- [ ] **Step 5: Commit** `git add -A && git commit -m "style: Blueprint whiteprint tokens, self-hosted fonts, CircuitJS on the same sheet"`

---

### The bench layout (shared by Tasks 8a and 8b)

App screen: density is the design, controls 36 px with a 44 px hit target.
- Grid: top bar 48 px; below it `minmax(0, 1fr) 400px`, canvas left, inspector right on `--color-paper-2` with a 1 px `--color-rule-2` left keyline. Under 60rem the inspector stacks below a 60vh canvas.
- **Top bar:** wordmark `CIRCUIT SKETCHER` (Chakra Petch 600, the only uppercase); the native example `<select>` with `<optgroup label="Starter">` and `<optgroup label="Harder">`; run mode text, `Replays of real runs` or `Live runs`, in `--color-muted`; `About` as a text link.
- **Inspector**, sections in this order, each an `h3` in Chakra Petch 600 sentence case with 24 px above and 8 px below:
  1. **Check.** Issue rows in a keylined register: severity word (`Error` in pencil, `Warning` in ink), the message, part ids in Plex Mono. States: loading (three skeleton rows the height of real ones), empty drawing (`Draw a part or load an example. Checks run as you edit`), simulator off (the existing note), request error (`role="alert"`), clean (`No problems found`). The flagged-parts snapshot below, white ground, caption `Flagged parts`.
  2. **Fix.** `Fix it`, ink fill, full width of the section, shown when an error exists and no run is active; the sign-in notice below when it applies.
  3. **Run.** `RunTimeline`: fixed steps `Read the drawing`, `Check`, `Propose a fix`, `Your approval`, `Apply`, `Simulate`, `Explain`. Each row: state word (`waiting`, `working`, `done`, `failed`) in muted text, the label, elapsed seconds in mono (`3.4 s`). A second round adds `Round 2` above its steps. The replay badge becomes one muted line: `Replay of a real run, gemini-3.5-flash-lite, 2026-12-08`.
  4. **Proposed fix.** The reason as one paragraph; ops as a register (`Change`, `Part`, `Detail`, `Value` with its unit); value inputs inline in the Value cell. Buttons: `Approve` (ink fill), `Approve with my values` (outline, enabled only after a valid change, as today), `Reject` (text). When the card appears the canvas shows the proposal (below).
  5. **Proof**, the signature. After the post-run check: title `Checked by ngspice`; one row per measurement with a limit on a part the run touched or the check flagged. A dimension string from 0 to `min(1.15 × max(before, after, limit), 3 × limit)`, a tick at the limit labelled `limit 20.0 mA`, the before value marked in pencil and the after value in ink, and the figures in mono, `96.4 mA` then `17.8 mA`. A value past the strip's end sits at the end behind a break mark, its figure still printed in full, so a huge before current never squashes the limit and the after value into a sliver. A part with no before value (it was added by the fix, or the simulation could not run before, as with no ground) shows only its after value, labelled `new part` or `no value before the fix`. Measurements without a limit (op-amp output) are a two-column register. A summary line: `1 error before, none after`. With no simulation after the fix: the existing `Not verified: the simulator is unavailable.` and no strip.
  6. **Explanation.** Plain paragraph, 16 px body.
- **Canvas while a run is active:** the transparent overlay stays (`role="status"`), its message moves to a 32 px band across the canvas top on `--color-paper-2`: `The agent is working. The drawing is read-only until it finishes` or, during approval, `Showing the proposed fix` with a `Show current drawing` toggle.

---

### Task 8a: Figures, run timeline and proof

**Files:**
- Create: `web/src/units.ts`, `web/src/RunTimeline.tsx`, `web/src/ProofPanel.tsx`
- Modify: `web/src/runState.ts`, `web/src/RunPanel.tsx`
- Test: `web/src/units.test.ts`, `web/src/runState.test.ts`, `web/src/RunTimeline.test.tsx`, `web/src/ProofPanel.test.tsx`, `web/src/RunPanel.test.tsx`

**Interfaces:**
- `units.ts`: `formatSI(value: number, unit: 'A' | 'W' | 'V' | 'ohm'): string`, three significant figures, prefixes p to M, `µ` for micro, `Ω` for ohm, one space before the unit. One format for every figure on screen, in tabular numerals.
- `runState.ts`: `RunView.log` is replaced by `steps: Step[]` (`{ node, label, state, startedMs, endedMs, round }`) and `error: string | null`. Node events map to steps through the existing `NODE_LABELS` keys.
- `ProofPanel` props: `{ before: CheckResponse | null; after: CheckResponse; touched: string[] }`, plus a pure `stripScale(before, after, limit)` returning the strip's end and which values sit past it.

**Tests that change:** `RunPanel.test.tsx` (log lines become timeline steps), `runState.test.ts` (steps instead of log).

- [ ] **Step 1: Write the failing tests.**
  - `units.test.ts`: `formatSI(0.0964, 'A')` is `96.4 mA`; `formatSI(470, 'ohm')` is `470 Ω`; `formatSI(4700, 'ohm')` is `4.70 kΩ`; `formatSI(0.000012, 'A')` is `12.0 µA`.
  - `runState.test.ts`: node events `ingest, check, quickfix` give three steps with the last `working`; an `approval` marks `Your approval` as `working`; a second `quickfix` after `verify` starts round 2; `error` sets the step to `failed` and `error` to the detail.
  - `RunTimeline.test.tsx`: renders the seven labels; elapsed shows `3.4 s` for a 3400 ms step.
  - `ProofPanel.test.tsx`:
    - LED 0.0964 A before, 0.0178 A after, limit 0.02: shows `96.4 mA`, `17.8 mA` and `limit 20.0 mA`;
    - `stripScale(2.5, 0.0178, 0.02)` ends at 0.06 (3 x limit) with the before value past the end, and the panel still prints `2.50 A`;
    - no before value: only the after value, labelled `new part` or `no value before the fix`;
    - `after.sim.ok` false: `Not verified: the simulator is unavailable.` and no strip.
- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement** to the bench layout above.
- [ ] **Step 4: Run** `npm --prefix web test`. Expected: all pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: SI figures, run timeline and the ngspice proof panel"`

---

### Task 8b: Shell, inspector, approval register and fix preview

**Files:**
- Create: `web/src/TopBar.tsx`, `web/src/Inspector.tsx`, `web/src/preview.ts`
- Modify: `web/src/App.tsx`, `web/src/IssueList.tsx`, `web/src/ApprovalCard.tsx`, `web/src/useRun.ts`, `web/src/app.css`
- Test: `web/src/preview.test.ts`, `web/src/ApprovalCard.test.tsx`, `tests/e2e/test_replay.py`

**Interfaces:**
- `preview.ts`: `previewXml(xml: string, ops: EditOp[]): Promise<string>` posts to `/api/preview`.
- **The preview starts from the run's own XML, never a fresh export.** Recorded ops name parts by the IDs the importer gave the XML the run started from, and `sim.exportCircuit()` can order elements differently, which can renumber them. So `useRun` keeps `runXml`: the gallery XML for a replay, the export it posted for a live run. On an `approval` event it saves `shown = sim.exportCircuit()` (for the restore), calls `previewXml(runXml after earlier rounds' ops, ops)`, and imports the result. The fetch and import are awaited inside `useRun`'s sequential event loop, so a later `canvas_update` can never land first. The toggle swaps between the two drawings; `Reject` re-imports `shown`; on approve, the `canvas_update` that follows replaces the preview as today.
- `App` keeps the check result taken when `Fix it` was clicked as the proof's `before`, and passes the parts named in the approved ops as `touched`.

**Tests that change:** `tests/e2e/test_replay.py` (the badge text and the proof title). Accessible names in the Global Constraints stay.

- [ ] **Step 1: Write the failing tests.**
  - `preview.test.ts` (fake `fetch` and a fake sim): an approval previews from `runXml`, not from `sim.exportCircuit()`; reject re-imports exactly `shown`; a `canvas_update` queued right behind the approval is applied after the preview import; a 422 keeps the canvas unchanged and shows the reason in the card.
  - `ApprovalCard.test.tsx`: existing cases still pass with the register layout.
- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement** to the bench layout above. Motion: colour and background transitions on hover at `--dur-micro`, nothing else moves; `prefers-reduced-motion` turns them off. Every control has `:focus-visible` in `--color-ink`, 2 px, offset 2 px.
- [ ] **Step 4: Update and run** `tests/e2e/test_replay.py`: load `LED with no resistor`, `Fix it`; within 15 s the approval card is shown, the proof title `Checked by ngspice` appears, and the issue list shows `No problems found`. Add the same for `led_overcurrent`, asserting a strip with `limit 20.0 mA`. The preview itself is covered by `preview.test.ts`, not by timing in the e2e test (a replay's 400 ms gap makes that a race).
- [ ] **Step 5: Run** `npm --prefix web test`, `uv run pytest -q`, `uv run pytest -m e2e tests/e2e/test_replay.py -v`. Expected: all pass.
- [ ] **Step 6: Commit** `git add -A && git commit -m "feat: bench shell, inspector and fix preview before approval"`

---

### Task 9: Sweep and screenshots

- [ ] **Step 1: Lint.** With the dev server up: `node ~/.claude/skills/hallmark/scripts/sloplint.mjs web/src --scope app --render --url http://localhost:5173/`. Fix every FAIL, fix or waive every REFLEX on the record (waivers in the stamp block of `app.css`), and re-run until clean. Then `npm --prefix web run lint`.
- [ ] **Step 2: Unslop checklist.** Walk the checklist at the end of the Unslop skill against the rendered screen; anything still in the audit list above gets fixed.
- [ ] **Step 3: Finish review** in fresh context, per Hallmark `gates.md` § 6 (a subagent reads its own prompt). Act on its first word and fix what it lists.
- [ ] **Step 4: Browser check** in the built-in browser at 1280 x 800 and 390 x 844: every gallery example loads; the replay flow runs on `led_no_resistor`, `led_overcurrent` and `npn_floating_base`; keyboard alone reaches `Fix it`, the approval buttons and the example select with a visible focus ring; no console errors.
- [ ] **Step 5: Screenshots for the post** into `docs/design-notes/img/`: `bench-check.png` (an example with its flag), `bench-approval.png` (the proposal on the canvas and the card), `bench-proof.png` (the proof strip after `led_overcurrent`), at 1440 x 900.
- [ ] **Step 6: Commit** `git add -A && git commit -m "style: sweep fixes and bench screenshots"`

---

### Task 10: Deploy and outcomes

- [ ] **Step 1: Deploy** with `deploy/deploy.sh` as in Plan 3. Then against the public URL: `BASE_URL=https://<host> uv run pytest -m e2e tests/e2e/test_live_check.py tests/e2e/test_replay.py -v`. Open the site once and confirm no CSP violation in the console.
- [ ] **Step 2: Optional E1 rerun (owner, keys).** The prompt lost the layout boxes in Task 1. If keys and quota allow, rerun E1 arm 1 on the dev split and add the row to `benchmark.md` with the input token change; if not, say so in the outcomes doc.
- [ ] **Step 3: Write** `docs/design-notes/plan-3b-outcomes.md`: exit criteria with evidence, before and after layout screenshots, examples kept or dropped with reasons, the sloplint result line, open issues.
- [ ] **Step 4: Commit** `git add -A && git commit -m "docs: plan 3b outcomes"`. Branch ready for review; nothing pushed.

---

## Exit criteria for Plan 3b

- `uv run pytest -q`, `-m integration`, `-m postgres`, `-m e2e` and `npm --prefix web test` pass.
- Every gallery fix and every replay `canvas_update` has no diagonal wire, no overlapping parts and the same nets after a round trip; untouched drawings reproduce exactly.
- The public URL shows the bench; the replay of `led_overcurrent` (or, if it was dropped, another rating example) ends with a proof strip of real ngspice values.
- `sloplint --scope app` ends with 0 FAIL; the finish review's fixes are in.
- Screenshots and `plan-3b-outcomes.md` are committed. Nothing is pushed.

## Deferred

- **Plan 4** (unchanged): sign-in, quotas, live runs on the public URL, undo and fork in the app.
- Markers drawn on the live canvas instead of a snapshot (needs CircuitJS's view transform through a stable API).
- Export of `timer555`, current sources and pulse sources, so the gallery can show them.
- An Unslop story video of the redesign, if the post wants one.
