# Plan 2: CircuitJS Bridge and Live Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A user draws in a self-hosted CircuitJS. Within 1 second the app lists rule problems and marks the offending parts on a snapshot of the drawing. No model calls anywhere. This plan also closes the six Plan 1 follow-ups.

**Architecture:**
- The browser sends CircuitJS's XML export to `POST /api/check`.
- Python imports it into the circuit schema (posts merged into nodes) and runs `check_rules`. When the circuit can simulate, it also runs an operating-point sim. It returns issues with coordinates.
- The frontend injects markers into CircuitJS's own SVG snapshot and shows it as an image.
- An exporter turns a `Circuit` back into CircuitJS XML. It is used now for gallery circuits and in Plan 3 for agent edits.

**Tech Stack:**
- Python 3.12, FastAPI, uvicorn, defusedxml, pydantic v2, pytest.
- Vite, React, TypeScript, vitest.
- Playwright for Python (e2e and fixture capture).
- Node 20+ to build CircuitJS from source.

**Spec:** `docs/superpowers/specs/2026-12-01-circuit-sketcher-design.md`, sections 4 (Q2, C1, C5, C7), 5, 6 and 13 (week 2).

**Spike:** `docs/spikes/circuitjs-api.md`, covering the XML format, the API, coordinates and the GPL notice.

Read both before starting.

## Global Constraints

- Everything in Plan 1's Global Constraints still applies.
- The XML from the browser is untrusted input.
  - Parse it only with `defusedxml`.
  - Before doing anything else, reject bodies over 200 KB and circuits over 400 elements.
- `/api/check` never calls a model.
  - It must answer in under 1 s at p95 locally.
  - The operating-point sim has a time budget of 3 s. When the sim would run past it, the check returns `sim.ok = false` instead of waiting.
- CircuitJS is built from source at one pinned upstream tag.
  - It is served unmodified except for one patch file, which removes the Dropbox script.
  - The patch, `COPYING.txt`, the upstream URL and the tag ship together.
  - App code stays MIT and talks to CircuitJS only through its JS API.
- No CircuitJS source and no upstream example circuit is committed into this repo. Both are fetched at build or test time into gitignored folders.
- Pin positions for multi-pin parts (BJT, op-amp) come from observing the running CircuitJS (Task 6). They are never copied from upstream source.
- The browser never renders CircuitJS's SVG as live DOM. It is shown through `<img src="data:image/svg+xml,...">`, so nothing in it can run.
- No em dashes in UI copy, issue messages or docs.

## Review Focus

1. **Hostile XML.** Inputs: billion laughs, external entities, 5 MB of whitespace, 10,000 wires. Expect a 413 or 422 within 100 ms and no memory spike. Pinned in Tasks 5 and 9.
2. **Out-of-order responses while drawing.** The user edits fast, and an older `/check` answer arrives after a newer one. Expect the UI to show only the newest. Pinned in Task 11.
3. **An unsupported part in the middle of a net.** Expect one `UNSUPPORTED_PART` warning and no `FLOATING_NODE` on the nodes it touches. Pinned in Tasks 5 and 9.
4. **Rotated or mirrored BJTs and op-amps.** Expect the correct pin on each net in every orientation. Pinned in Task 6.
5. **Sim worker down or slow, or an empty circuit.** Expect static rule issues with `sim.ok = false`. Never a 500, never a hang. Pinned in Task 9.

---

### Task 0: Merge Plan 1, decision log, Python pin, photo cut recorded

**Files:**
- Create:
  - `docs/rulings.md`
  - `.python-version` (content `3.12`)
- Modify:
  - `docs/verify/day1.md`: link to `docs/rulings.md`, and move the unchecked account items into a section named "Owner checks, due before Plan 7".

The design doc already records the photo cut and the v1/v2 release split (Q9). Those edits and this plan file sit uncommitted in the working tree.

- [ ] **Step 1: Merge.**
  - On `plan-1-circuit-core`, commit the uncommitted docs: `git add docs/superpowers && git commit -m "docs: plan 2, photo cut, v1/v2 release split"`.
  - On `main`, run `git merge --no-ff plan-1-circuit-core -m "merge: plan 1 circuit core"`.
  - Then run `git switch -c plan-2-circuitjs-bridge`.
- [ ] **Step 2: Write `docs/rulings.md`.** One line each, with date and reason:
  - GPG_KEY in the worker image is a public fingerprint from the base image. It is not passed to ngspice.
  - Photo gate: one prompt fix, then no more tuning, so the prompt does not overfit the 53 images.
  - `day1.md` was filled from public pages. The account checks are still pending.
  - Use `127.0.0.1` instead of `localhost`, because the IPv6-first lookup costs about 2 s on Windows.
  - The photo-gate filter ran on 21% of the dataset, because 60 samples did not need the full download.
  - The Plan 1 review ran on Opus 5.5 because Fable 5.2 needed credits.
  - `spiceinit` is replaced by `SPICE_ASCIIRAWFILE=1`, which ngspice reads from the environment. The child process gets only `PATH` and that variable.
  - `spice_import` node-name collisions and the first-line title rule stay as they are. Only the cut photo path uses them.
  - The photo path is cut. It scored 7 of 53 (13.2%) on gemini-3.1-flash-lite, against an 80% bar.
- [ ] **Step 3: Investigate the noninverting `detach_pin` sim failure.**
  - Run that example through `run_netlist` and read the ngspice log.
  - Add a ruling line naming the cause. The expected cause is a node with no DC path, which gives a singular matrix.
  - If the cause is a netlist bug instead, stop and report it.
- [ ] **Step 4: Run** `uv python pin 3.12`, then `uv sync --all-groups`, then `uv run pytest -q`. Expected: 197 passed on Python 3.12.
- [ ] **Step 5: Commit** `git add -A && git commit -m "docs: rulings log, python pin, photo cut recorded"`

---

### Task 1: Signed and uppercase-exponent values

**Files:**
- Modify: `src/circuit_sketcher/circuit/units.py`
- Test: `tests/test_units.py`

**Interfaces:**
- Produces: `parse_value` with the same signature. It now accepts a leading `+` or `-` and an `E` exponent.
- The schema's positivity checks for `r`, `c`, `l` and ratings still reject negatives.

- [ ] **Step 1: Add failing tests**

```python
@pytest.mark.parametrize("s,expected", [
    ("-5", -5.0), ("+5", 5.0), ("-12V", -12.0), ("1E3", 1e3), ("-4k7", -4700.0),
    ("-1.5m", -1.5e-3), (-3, -3.0), ("2.5E-6", 2.5e-6),
])
def test_parse_signed(s, expected):
    assert math.isclose(parse_value(s), expected, rel_tol=1e-12)

@pytest.mark.parametrize("bad", ["--5", "+-5", "5-", "- 5", "1E", "E3"])
def test_parse_signed_rejects(bad):
    with pytest.raises(ValueError):
        parse_value(bad)

def test_negative_resistance_still_rejected(led_circuit):
    from circuit_sketcher.circuit.edits import apply_edits, SetParam, EditError
    with pytest.raises(EditError):
        apply_edits(led_circuit, [SetParam(component="R1", param="r", value="-4k7")])
```

- [ ] **Step 2: Run** `uv run pytest tests/test_units.py -v`. Expected: the new cases FAIL.
- [ ] **Step 3: Implement.**
  - Add an optional sign group in front of both `_PLAIN_RE` and `_INFIX_RE`.
  - Make the exponent letter case-insensitive.
  - `"1E3"` must parse as an exponent, never as a prefix. There is no `E` prefix.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "fix: parse_value accepts signs and uppercase exponents"`

---

### Task 2: SetParam keeps booleans

**Files:**
- Modify: `src/circuit_sketcher/circuit/edits.py`
- Test: `tests/test_edits.py`

**Interfaces:**
- Produces: `SetParam.value: bool | float | str`, checked left to right so `True` stays `True`.
- `apply_edits` raises `EditError` when a bool is set on a numeric param, or a number on `closed`.

- [ ] **Step 1: Add failing tests**

```python
def test_switch_toggle(make):
    c = make([("V1","vsource",{"p":"a","n":"0"},{"dc":5}), ("S1","switch",{"a":"a","b":"b"},{"closed": False}),
              ("R1","resistor",{"a":"b","b":"0"},{"r":1000})])
    assert apply_edits(c, [SetParam(component="S1", param="closed", value=True)]).component("S1").params["closed"] is True

def test_bool_on_numeric_param_rejected(led_circuit):
    with pytest.raises(EditError):
        apply_edits(led_circuit, [SetParam(component="R1", param="r", value=True)])

def test_number_on_closed_rejected(make):
    c = make([("V1","vsource",{"p":"a","n":"0"},{"dc":5}), ("S1","switch",{"a":"a","b":"0"},{"closed": False})])
    with pytest.raises(EditError):
        apply_edits(c, [SetParam(component="S1", param="closed", value=1.0)])
```

- [ ] **Step 2: Run** `uv run pytest tests/test_edits.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Use `Field(union_mode="left_to_right")` with `StrictBool` first.
  - If the schema does not yet reject a bool on a numeric param (or a number on `closed`), add that check where component params are normalized in `schema.py`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "fix: SetParam keeps booleans and rejects type mismatches"`

---

### Task 3: Rule tests pin components, nodes and coordinates

**Files:**
- Modify: `tests/test_rules.py`, `tests/test_schema.py`

**Interfaces:** none new. These tests protect the contract that Plan 2's markers depend on: `Issue.components`, `Issue.nodes` and `Issue.coords`.

- [ ] **Step 1: Rewrite every per-code test so it asserts `(code, components, nodes)`, not just the code.** For example:

```python
def test_led_across_source(make):
    c = make([("V1","vsource",{"p":"vcc","n":"0"},{"dc":9}), ("D1","led",{"a":"vcc","k":"0"},{"vf":2,"if_max":0.02})])
    assert [(i.code, i.components) for i in check_rules(c)] == [("LED_NO_RESISTOR", ("D1",))]
```

  - Fill each `nodes` value from what `rules.py` returns today.
  - If a value would put a marker on the wrong part, fix `rules.py` and say so in the commit message.
- [ ] **Step 2: Fix the schema test.** In `tests/test_schema.py`, the bare `ValidationError` catch near line 47 must also assert that the message names the field.
- [ ] **Step 3: Add `test_every_issue_has_coords_when_layout_present`.**
  - Take every `FaultExample` from `generate_faults(50, seed=7)`.
  - Add a distinct layout box for every component.
  - Every issue that names components must have `len(coords) == len(components)`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "test: rule issues pin components, nodes and coords"`

---

### Task 4: Build CircuitJS from source at a pinned tag

**Files:**
- Create:
  - `third_party/circuitjs/VERSION`: line 1 the upstream URL, line 2 the tag or commit, line 3 the entry HTML file name.
  - `third_party/circuitjs/remove-dropbox.patch`
  - `third_party/circuitjs/NOTICE.md`: the GPL header from the spike doc, the source link at the tag, and the list of changes (only the patch).
  - `scripts/build_circuitjs.py`
- Modify: `.gitignore` (add `build/` and `web/public/circuitjs/`)

**Interfaces:**
- Produces `uv run python scripts/build_circuitjs.py`. It:
  1. checks out `https://github.com/pfalstad/circuitjs1` at the pinned ref into `build/circuitjs-src/`;
  2. applies the patch;
  3. runs `npm ci` and `npm run build` in `ts/`;
  4. copies the build output to `web/public/circuitjs/`.
- It exits non-zero if the patch does not apply or the entry HTML is missing.
- Later tasks read the entry file name from `VERSION` line 3 and never hard-code it.

- [ ] **Step 1: Pick the ref.**
  - Use the newest release tag of `pfalstad/circuitjs1`. If there are no tags, use the newest commit on the default branch.
  - Write it to `VERSION`.
  - Before cloning, tell the user the repository URL and its approximate size, and wait for a yes.
- [ ] **Step 2: Write the patch.** It removes only the Dropbox `<script>` tag. The spike removed it from `circuitjs.html`; find the source file it comes from at the pinned ref.
- [ ] **Step 3: Write and run `build_circuitjs.py`** (stdlib `subprocess` and `shutil` only). Expected: `web/public/circuitjs/` holds the entry HTML plus all lazy chunks, including the LED chunk.
- [ ] **Step 4: Add Playwright.**
  - Add `playwright` and `pytest-playwright` to the dev group, then run `uv run playwright install chromium`.
  - Add an `e2e` marker to `pyproject.toml` and add it to the default deselect list next to `integration` and `network`.
- [ ] **Step 5: Write the build smoke test** `tests/e2e/test_circuitjs_build.py` (marker `e2e`).
  - Serve `web/public/` with `http.server` on a free port, and open a page holding the iframe.
  - Assert that `CircuitJS1` exists.
  - Assert that `importCircuit` of the spike's LED classic text, followed by `exportCircuit()`, contains `<LED`.
  - Assert that no console error contains `can't load element classes`.
  - Assert that no request goes to a host other than 127.0.0.1.
- [ ] **Step 6: Run** `uv run pytest -m e2e -v`. Expected: pass.
- [ ] **Step 7: Commit** `git add -A && git commit -m "build: CircuitJS from source at a pinned tag with GPL notice"`

---

### Task 5: XML import for two-pin parts

**Files:**
- Create:
  - `src/circuit_sketcher/circuitjs/__init__.py`
  - `src/circuit_sketcher/circuitjs/xml_import.py`
  - `scripts/capture_cjs_fixtures.py`
  - `tests/fixtures/circuitjs/*.xml`: captured from our own small circuits only.
- Modify: `pyproject.toml` (add `defusedxml` to dependencies)
- Test: `tests/test_xml_import.py`

**Interfaces:**
- Consumes: `Circuit`, `Box`, `parse_value`.
- Produces:
  - `class CircuitJSImportError(ValueError)`, raised for unreadable or oversized input.
  - `ImportResult(circuit: Circuit, unsupported_nodes: frozenset[str])`, a frozen dataclass.
  - `import_circuitjs(xml: str) -> ImportResult`.
  - Constants `MAX_BYTES = 200_000` and `MAX_ELEMENTS = 400`.
- Fixtures are read with the existing `fixture_text("circuitjs/<name>.xml")`.

**Input checks:**
- The root must be `<cir>`. Anything else raises `CircuitJSImportError("not a CircuitJS circuit")`.
- Check the byte size before parsing. Check the element count right after parsing.

**Geometry:**
- Every element has `x="x1 y1 x2 y2"`. Two-pin posts are `(x1, y1)` and `(x2, y2)`.

**Tag mapping:**

| Tag | Kind | Pins | Params |
|---|---|---|---|
| `r` | resistor | a=(x1,y1), b=(x2,y2) | `r` |
| `c` | capacitor | a, b | `c` |
| `l` | inductor | a, b | `l` |
| `v` with `wf="0"` | vsource | n=(x1,y1), p=(x2,y2) | `dc = maxv + bias` (bias attribute name from the Step 1 capture; 0 when absent) |
| `v` with `wf="1"` | vsource | n, p | `sine {offset: bias, amp: maxv, freq: fr}`, `ac = maxv` |
| `d` | diode | a=(x1,y1), k=(x2,y2) | none |
| `LED` | led | a, k | `vf = 2.0`, `if_max = mbc` (default 0.02); colour from `cr cg cb`, mapped to the nearest of red, green, blue, white |
| switch tag (Step 1) | switch | a, b | `closed` from the captured attribute |
| rail tag (Step 1) | vsource | p=(x1,y1), n=`"0"` | `dc` from the captured attribute |
| `w` | wire | joins its two posts | none |
| `g` | ground | its single post (x1,y1) joins node `"0"` | none |
| anything else | unsupported | none | `"<tag> at (x1,y1)"` is added to `Circuit.unsupported`; its posts go into `unsupported_nodes` |

`Circuit.unsupported` already makes `check_rules` emit one `UNSUPPORTED_PART` warning per entry (rules.py line 144).

**Nodes:**
- Build them with union-find over post coordinates. Wires union their two endpoints. A wire's interior connects nothing.
- The group containing any ground post is `"0"`.
- Other groups are named `n1`, `n2`, ... in order of their smallest `(y, x)` post, so names are deterministic.

**IDs and layout:**
- Each kind gets a prefix and a counter in document order: `R`, `C`, `L`, `V`, `D` (diode and LED), `S`, `Q`, `U`.
- Each component's layout box comes from its `x` attribute.

**Live state:**
- Live-state attributes (`vd`, `i`, `vBE`, `vBC`, `iv`, `sr`) are never read, so the result does not change while the sim runs.

- [ ] **Step 1: Capture fixtures.**
  - Write `scripts/capture_cjs_fixtures.py`. It uses Playwright against the Task 4 build: for each case it imports hand-written classic text, pauses the sim, calls `exportCircuit()`, and saves the XML to `tests/fixtures/circuitjs/<name>.xml`.
  - Cases:
    - `led_ok`, `led_no_resistor`, `rc_lowpass_ac` (5 V, 1 kHz), `divider_dc`;
    - `dc_source_with_bias`, with a non-default bias, to learn the attribute name;
    - `rail_5v`, `switch_open`, `switch_closed`, to learn their tags and attributes;
    - `unsupported_middle`: a resistor, then an unsupported part (for example a fuse or a potentiometer) in series, then another resistor.
  - Record the discovered tag and attribute names as named constants at the top of `xml_import.py`. Each constant gets a comment naming the fixture that showed it.
- [ ] **Step 2: Write the failing tests**

```python
import pytest
from circuit_sketcher.circuitjs.xml_import import import_circuitjs, CircuitJSImportError, MAX_BYTES
from circuit_sketcher.circuit.rules import check_rules
from circuit_sketcher.circuit.match import netlist_match

def cjs(fixture_text, name):
    return fixture_text(f"circuitjs/{name}.xml")

def test_led_no_resistor_flags_the_led(fixture_text):
    r = import_circuitjs(cjs(fixture_text, "led_no_resistor"))
    assert [(i.code, i.components) for i in check_rules(r.circuit)] == [("LED_NO_RESISTOR", ("D1",))]
    assert "D1" in r.circuit.layout

def test_led_ok_matches_hand_built(fixture_text, led_circuit):
    assert netlist_match(import_circuitjs(cjs(fixture_text, "led_ok")).circuit, led_circuit)

def test_ac_source(fixture_text):
    v = import_circuitjs(cjs(fixture_text, "rc_lowpass_ac")).circuit.component("V1")
    assert v.params["sine"]["freq"] == 1000 and v.params["ac"] == 5

def test_unsupported_part_reports_its_nodes(fixture_text):
    r = import_circuitjs(cjs(fixture_text, "unsupported_middle"))
    assert len(r.circuit.unsupported) == 1 and len(r.unsupported_nodes) == 2

def test_deterministic(fixture_text):
    x = cjs(fixture_text, "divider_dc")
    assert import_circuitjs(x).circuit == import_circuitjs(x).circuit

def test_live_state_ignored(fixture_text):
    x = cjs(fixture_text, "rc_lowpass_ac")
    assert import_circuitjs(x.replace('vd="0"', 'vd="-1.0915"')).circuit == import_circuitjs(x).circuit

@pytest.mark.parametrize("xml", [
    '<?xml version="1.0"?><!DOCTYPE cir [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><cir>&b;</cir>',
    '<?xml version="1.0"?><!DOCTYPE cir [<!ENTITY e SYSTEM "file:///etc/passwd">]><cir>&e;</cir>',
    "<html/>", "not xml", "",
])
def test_hostile_or_bad_input(xml):
    with pytest.raises(CircuitJSImportError):
        import_circuitjs(xml)

def test_size_caps():
    with pytest.raises(CircuitJSImportError, match="too large"):
        import_circuitjs("<cir>" + " " * MAX_BYTES + "</cir>")
    with pytest.raises(CircuitJSImportError, match="too many"):
        import_circuitjs("<cir>" + '<w x="0 0 16 0" f="0"/>' * 401 + "</cir>")
```

  - If `rc_lowpass_ac.xml` has no `vd="0"` attribute, use a live attribute that it does contain.
  - Add one test each for `rail_5v`, both switch states and `dc_source_with_bias`.
- [ ] **Step 3: Run** `uv run pytest tests/test_xml_import.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement** `xml_import.py` as specified above.
- [ ] **Step 5: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 6: Commit** `git add -A && git commit -m "feat: CircuitJS XML import for two-pin parts"`

---

### Task 6: BJT and op-amp pins by observation

**Files:**
- Create:
  - `src/circuit_sketcher/circuitjs/geometry.py`
  - `scripts/probe_cjs_pins.py`
  - `tests/fixtures/circuitjs/pins/*.json`
  - `tests/fixtures/circuitjs/noninverting_amp.xml`
- Modify:
  - `src/circuit_sketcher/circuitjs/xml_import.py`
  - `src/circuit_sketcher/circuit/schema.py` (new `hidden` field)
  - `src/circuit_sketcher/circuit/rules.py` (skip hidden parts)
- Test: `tests/test_geometry.py`, `tests/test_schema.py`, `tests/test_rules.py`

**Interfaces:**
- Produces `posts(tag: str, x1: int, y1: int, x2: int, y2: int, flags: int) -> dict[str, tuple[int, int]]`.
  - Tag `t` has pin names `c`, `b`, `e`.
  - Tag `a` has pin names `inp`, `inn`, `out`.
- Import maps `t` to `npn` when `pn == 1`, else to `pnp`, with `beta = be`.
- New schema field `Circuit.hidden: tuple[str, ...] = ()`. Unknown IDs in it are a validation error.

**Op-amp supplies:**
- An op-amp in CircuitJS has internal rails (`ma`, `mi`), not supply pins.
- Import adds two hidden supply sources for each op-amp `U<k>`:
  - `V<n>`: from node `vp_u<k>` to `"0"`, with `dc = ma`.
  - `V<n+1>`: from node `vn_u<k>` to `"0"`, with `dc = mi`.
- The op-amp's `vcc` and `vee` connect to those two nodes, and both source IDs are listed in `hidden`.
- `check_rules` ignores components in `hidden` when it reports `SHORT_SOURCE` or `FLOATING_NODE`.
- The exporter (Task 7) does not draw hidden components.

**How the probe works (no upstream source is copied):**
- `probe_cjs_pins.py` places one BJT and one op-amp in 8 orientations: 4 rotations, each with and without the mirror flag. Read the flag bit meanings from exported fixtures.
- For each candidate post position, it attaches a wire to its own DC rail at a distinct voltage.
- It reads each terminal's voltage through `getElements()[i].getVoltage(n)` and records which candidate point reached which terminal.
- Results go to `tests/fixtures/circuitjs/pins/<tag>_<orientation>.json` as `{pin_name: [dx, dy]}`, relative to `(x1, y1)`.
- `geometry.py` is a small formula written from those observations: offsets as a function of `(x2-x1, y2-y1)` and `flags`.

- [ ] **Step 1: Run the probe** and commit the JSON observations. If a terminal never reaches any candidate point, the probe prints the element's `getPostCount()` and stops. Report that rather than guessing.
- [ ] **Step 2: Capture `noninverting_amp.xml`** with `capture_cjs_fixtures.py`: an op-amp with 10k/1k feedback and rails of ±12 V.
- [ ] **Step 3: Write the failing tests.**
  - `test_geometry.py` is parametrized over every JSON file: `posts(...)` must equal the observed positions exactly.
  - Import test: `noninverting_amp.xml` imports to a circuit where `netlist_match` against Plan 1's `TEMPLATES["noninverting"]` is true. Drop the hidden supply sources before comparing if the template models supplies differently, and write down which way it went in the test.
  - Schema test: a `hidden` entry with an unknown ID is rejected.
  - Rules test: a hidden source across a node produces no `SHORT_SOURCE`.
- [ ] **Step 4: Run** `uv run pytest tests/test_geometry.py -v`. Expected: FAIL.
- [ ] **Step 5: Implement** `geometry.py`, the `hidden` field, the rules change and the import mapping.
- [ ] **Step 6: Run** `uv run pytest -q`. Expected: all pass, including the Plan 1 tests (the new field has a default).
- [ ] **Step 7: Commit** `git add -A && git commit -m "feat: BJT and op-amp pins from observed CircuitJS geometry"`

---

### Task 7: XML export

**Files:**
- Create: `src/circuit_sketcher/circuitjs/xml_export.py`
- Test: `tests/test_xml_export.py`, `tests/e2e/test_export_loads.py`

**Interfaces:**
- Consumes: `Circuit`, `posts()` (Task 6), and the tag constants (Task 5).
- Produces `export_circuitjs(c: Circuit) -> str`: XML with a `<cir>` root and the default header attributes from the spike, `f="1" ts="0.000005" ic="10.2" cb="50" pb="50" vr="5" mts="5e-11"`.

**Layout:**
- Components with a layout box keep it.
- Components without one are placed in-module:
  - Two-pin parts are vertical, 128 px tall, 128 px apart, on a grid starting at (96, 96).
  - BJTs and op-amps go on their own row below.

**Connections:**
- For each node, sort its posts by `(x, y)` and join consecutive posts with one `w` element each. Diagonal wires are allowed.
- Node `"0"` also gets one `g` element, drawn 32 px downward from its first post.
- No two different nodes may share a post coordinate. If a layout would merge two nodes, raise `ValueError`.

**Not exported:**
- Hidden components are not drawn. Each op-amp's `ma` and `mi` come from its hidden supply sources' `dc`.
- `unsupported` entries are not exported. Plan 3 shows them as a note.

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuit.schema import Box
from evals.templates import TEMPLATES

def round_trip(c):
    return import_circuitjs(export_circuitjs(c)).circuit

@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_round_trip_templates(name):
    assert netlist_match(round_trip(TEMPLATES[name]), TEMPLATES[name])

@pytest.mark.parametrize("name", ["led_ok", "rc_lowpass_ac", "divider_dc", "noninverting_amp"])
def test_round_trip_captured(fixture_text, name):
    first = import_circuitjs(fixture_text(f"circuitjs/{name}.xml")).circuit
    assert netlist_match(round_trip(first), first)

def test_layout_kept(fixture_text):
    first = import_circuitjs(fixture_text("circuitjs/led_ok.xml")).circuit
    boxes = lambda c: sorted(tuple(b.model_dump().values()) for b in c.layout.values())
    assert boxes(round_trip(first)) == boxes(first)

def test_merging_layout_rejected(led_circuit):
    shared = {cid: Box(x1=0, y1=0, x2=0, y2=64 + 64 * k) for k, cid in enumerate(c.id for c in led_circuit.components)}
    with pytest.raises(ValueError):
        export_circuitjs(led_circuit.model_copy(update={"layout": shared}))
```

- [ ] **Step 2: Run** `uv run pytest tests/test_xml_export.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Browser check** in `tests/e2e/test_export_loads.py` (marker `e2e`). For every template:
  - `importCircuit(export_circuitjs(c))` in the real build gives no console error;
  - the browser's `exportCircuit()`, imported back, still matches the template.
- [ ] **Step 5: Run** `uv run pytest -q` and `uv run pytest -m e2e -v`. Expected: all pass.
- [ ] **Step 6: Commit** `git add -A && git commit -m "feat: CircuitJS XML export with auto layout"`

---

### Task 8: Example-corpus round trip

**Files:**
- Create: `scripts/export_cjs_examples.py`, `tests/corpus/test_cjs_examples.py`
- Modify: `pyproject.toml` (marker `corpus`, deselected by default)

**Interfaces:**
- `export_cjs_examples.py` writes `build/cjs-examples/<name>.xml` (gitignored).
  - It loads every upstream example circuit from the pinned checkout (`build/circuitjs-src/` examples folder) into the built CircuitJS with Playwright.
  - For each one it pauses the sim and exports.
  - A `manifest.json` records, per file, whether the export succeeded.

- [ ] **Step 1: Write the corpus test.** For every exported example:
  1. `import_circuitjs` raises no exception other than the size `CircuitJSImportError`.
  2. If the result has no `unsupported` entries, `import(export(import(x)))` matches `import(x)` by `netlist_match`.
  3. A printed summary gives the total, the fully supported count, and the top 10 unsupported tags with counts.
- [ ] **Step 2: Run** `uv run python scripts/export_cjs_examples.py`, then `uv run pytest -m corpus -v -s`.
  - Expected: checks 1 and 2 hold for every file.
  - Record the summary in `docs/spikes/circuitjs-api.md` under a new heading "Example corpus".
- [ ] **Step 3: Triage.**
  - A supported-only example that fails check 2 is an importer or exporter bug. Fix it, with a new captured fixture and unit test in the Task 5, 6 or 7 test file.
  - If one unsupported tag accounts for more than 10% of examples, note it in the spike doc as a candidate for a later plan. Do not add support now.
- [ ] **Step 4: Commit** `git add -A && git commit -m "test: CircuitJS example corpus round trip"`

---

### Task 9: `/api/check`

**Files:**
- Create:
  - `src/circuit_sketcher/check.py`
  - `src/circuit_sketcher/api/__init__.py`
  - `src/circuit_sketcher/api/app.py`
- Modify: `pyproject.toml` (add `fastapi` and `uvicorn` to dependencies)
- Test: `tests/test_check.py`, `tests/test_api_check.py`, `tests/test_sim_integration.py`

**Interfaces:**
- Consumes: `import_circuitjs`, `check_rules`, `simulate`, `Op`, `SimError`, `UnsupportedInSim`.
- Produces in `check.py`:
  - `CheckResult(circuit: Circuit, issues: list[Issue], sim_ok: bool, sim_error: str | None)`, a frozen dataclass.
  - `run_check(xml: str, sim: Callable[[Circuit], SimResult] | None = _default_sim, sim_budget_s: float = 3.0) -> CheckResult`. `_default_sim` is `simulate(c, [Op()])`. `sim=None` means no sim.
- HTTP `POST /api/check`:
  - Body: `{"circuitjs": str}`.
  - Response: `{"circuit": {...}, "issues": [...], "sim": {"ok": bool, "error": str | null}}`.
  - Errors: 413 for bodies over `MAX_BYTES`; 422 `{"detail": "<plain message>"}` for unreadable circuits; 429 when rate limited.
  - Never a 500 for user input.
- HTTP `GET /api/health` returns `{"ok": true}`.

**`run_check` steps:**
1. Import the circuit. If it has no components, return no issues and `sim_ok = False` with `sim_error = None`. Nothing drawn is not a fault.
2. Run static `check_rules(c)`.
3. Drop `FLOATING_NODE` issues whose nodes are all in `unsupported_nodes`.
4. If there are no `error` issues and the circuit has at least one source, simulate within `sim_budget_s` and add the issues from `check_rules(c, op)` that are not already present.
5. A `SimError`, a timeout or `UnsupportedInSim` gives `sim_ok = False` with a plain message. The static issues are still returned.

**Rate limit and size:**
- Rate limiting is an in-process token bucket per client IP, 4 requests per second with a burst of 8, in `app.py`. Mark it `# ponytail: single-process limit, move to Caddy in Plan 3`.
- The body size is checked from `Content-Length` and from the bytes actually read, before JSON parsing.

- [ ] **Step 1: Write the failing tests.** `test_check.py` uses fake `sim` callables:

```python
import time
from circuit_sketcher.check import run_check
from circuit_sketcher.sim.client import SimError

EMPTY = '<cir f="1" ts="0.000005" ic="10.2" cb="50" pb="50" vr="5" mts="5e-11"/>'

def test_static_error_skips_sim(fixture_text):
    called = []
    r = run_check(fixture_text("circuitjs/led_no_resistor.xml"), sim=lambda c: called.append(1))
    assert [i.code for i in r.issues] == ["LED_NO_RESISTOR"] and called == []

def test_sim_down_still_returns(fixture_text):
    def boom(c): raise SimError("worker unreachable")
    r = run_check(fixture_text("circuitjs/led_ok.xml"), sim=boom)
    assert r.sim_ok is False and "unreachable" in r.sim_error

def test_slow_sim_respects_budget(fixture_text):
    def slow(c): time.sleep(5)
    t = time.monotonic()
    r = run_check(fixture_text("circuitjs/led_ok.xml"), sim=slow, sim_budget_s=0.5)
    assert time.monotonic() - t < 1.0 and r.sim_ok is False

def test_unsupported_neighbours_not_floating(fixture_text):
    codes = [i.code for i in run_check(fixture_text("circuitjs/unsupported_middle.xml"), sim=None).issues]
    assert "UNSUPPORTED_PART" in codes and "FLOATING_NODE" not in codes

def test_empty_circuit():
    assert run_check(EMPTY, sim=None).issues == []
```

  `test_api_check.py` uses FastAPI's `TestClient` to check:
  - the 200 response shape;
  - a 413 for a body of `MAX_BYTES + 1`;
  - a 422 for `"<html/>"` with a plain `detail`;
  - a 429 after 9 rapid calls from one client;
  - a billion-laughs body returns 422 in under 100 ms.
- [ ] **Step 2: Run** `uv run pytest tests/test_check.py tests/test_api_check.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Run the sim in a `concurrent.futures` worker thread with `future.result(timeout=sim_budget_s)`, so the budget holds even when httpx blocks. Use a module-level executor; do not create one per request.
- [ ] **Step 4: Add the integration test** `test_check_led_ok_with_sim` (marker `integration`): `led_ok.xml` against the real worker gives `sim_ok is True` and no issues.
- [ ] **Step 5: Run** `uv run pytest -q`. Then, with the sim worker up, run `uv run pytest -m integration -v`. Expected: all pass.
- [ ] **Step 6: Commit** `git add -A && git commit -m "feat: /api/check with rule issues, bounded sim and rate limit"`

---

### Task 10: Frontend shell with CircuitJS and gallery

**Files:**
- Create:
  - `web/package.json`, `web/vite.config.ts`, `web/tsconfig.json`, `web/index.html`
  - `web/src/main.tsx`, `web/src/App.tsx`, `web/src/circuitjs.ts`, `web/src/About.tsx`
  - `web/src/gallery/index.ts`
  - `web/src/gallery/*.xml`: our own circuits, exported by `export_circuitjs` from hand-built `Circuit`s. Files: `led_no_resistor`, `led_ok`, `opamp_floating_input`, `rc_lowpass`.
  - `scripts/build_gallery.py`, which writes those XML files.
- Test: `web/src/circuitjs.test.ts`

**Interfaces:**
- `circuitjs.ts` produces:
  - `type Sim = { exportCircuit(): string; importCircuit(text: string): Promise<void>; getCircuitAsSVG(): void; setSimRunning(b: boolean): void; onanalyze?: () => void; onsvgrendered?: (sim: Sim, svg: string) => void }`
  - `waitForSim(iframe: HTMLIFrameElement, timeoutMs = 10000): Promise<Sim>`. It handles both the `oncircuitjsloaded` hook and a `CircuitJS1` that is already present.
  - `snapshotSvg(sim: Sim, timeoutMs = 1000): Promise<string>`
- `vite.config.ts` proxies `/api` to `http://127.0.0.1:8000`.
- The iframe src is `/circuitjs/<entry from VERSION>`, so it is the same origin in dev and in production.

**UI copy (exact):**
- Title: `Circuit Sketcher`
- Gallery label: `Start from an example`
- Gallery names: `LED with no resistor`, `LED with resistor`, `Op-amp with a floating input`, `RC low-pass filter`
- About page: heading `Licenses`, then the GPL notice text from the spike doc, then the upstream link with the pinned tag, then `Changes: one patch removing a third-party Dropbox script.`

- [ ] **Step 1: Scaffold** with `npm create vite@latest web -- --template react-ts`. Remove the template's demo content and add `vitest`.
- [ ] **Step 2: Write `circuitjs.test.ts`.** Use a fake iframe whose `contentWindow` gets `CircuitJS1` after 50 ms.
  - `waitForSim` resolves.
  - With no `CircuitJS1` and a 100 ms timeout, it rejects with `"CircuitJS did not load"`.
  - `snapshotSvg` resolves with the string passed to `onsvgrendered`.
- [ ] **Step 3: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 4: Implement.**
  - `circuitjs.ts`.
  - `App.tsx`: iframe on the left, side panel on the right, gallery select on top.
  - `About.tsx`.
  - `scripts/build_gallery.py`, then run it.
  - The gallery loader calls `importCircuit` on selection. The default selection is `LED with no resistor`.
- [ ] **Step 5: Run** `npm --prefix web test`. Expected: pass.
- [ ] **Step 6: Manual check.** Start `uv run uvicorn circuit_sketcher.api.app:app --port 8000` and `npm --prefix web run dev`. Load each gallery circuit and check that it renders with no console errors.
- [ ] **Step 7: Commit** `git add -A && git commit -m "feat: web shell with self-hosted CircuitJS and gallery"`

---

### Task 11: Live check loop, issue list and marked snapshot

**Files:**
- Create: `web/src/checkLoop.ts`, `web/src/markers.ts`, `web/src/IssueList.tsx`, `web/src/Snapshot.tsx`
- Modify: `web/src/App.tsx`
- Test: `web/src/checkLoop.test.ts`, `web/src/markers.test.ts`, `tests/e2e/test_live_check.py`

**Interfaces:**
- `createCheckLoop(opts: { exportCircuit: () => string; post: (xml: string, signal: AbortSignal) => Promise<CheckResponse>; onResult: (r: CheckResponse) => void; onError: (msg: string) => void; debounceMs?: number }) => { trigger(): void; dispose(): void }`
  - The debounce defaults to 300 ms.
  - Each trigger aborts the in-flight request and bumps a sequence number. Only the latest sequence's result reaches `onResult`.
  - It skips the POST when the export text equals the last text sent.
- `addMarkers(svg: string, issues: Issue[]): string`
  - It parses with `DOMParser`.
  - For each coordinate it appends one `<circle r="14" fill="none" stroke="#d00" stroke-width="3">` into the **first `<g>`**, so export coordinates apply directly (per the spike). Each circle gets a `<title>` with the issue message.
  - It returns serialized SVG. Input that is not SVG comes back unchanged.
- `IssueList` renders `<ul aria-live="polite">` with one item per issue.
  - Each item shows the message text. Severity `warning` gets warning styling.
  - Empty state copy: `No problems found.`
  - When `sim.ok` is false and there are components, it also shows `Simulation unavailable, showing drawing checks only.`
- `Snapshot` renders `<img alt="Circuit with problem markers" src={"data:image/svg+xml;charset=utf-8," + encodeURIComponent(markedSvg)}>`.
- Wiring in `App.tsx`:
  - `sim.onanalyze = loop.trigger`, and gallery loads also trigger the loop.
  - When a result arrives, call `snapshotSvg(sim)`, then `addMarkers`, then render.

- [ ] **Step 1: Write the failing unit tests**

```ts
// checkLoop.test.ts, with vi.useFakeTimers()
it("delivers only the newest result", async () => {
  const results: string[] = []
  let n = 0
  const post = (xml: string) => new Promise<any>(r => setTimeout(() => r({ tag: xml }), xml === "a" ? 500 : 10))
  const loop = createCheckLoop({
    exportCircuit: () => ["a", "b"][n++], post,
    onResult: r => results.push(r.tag), onError: () => {}, debounceMs: 0,
  })
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  loop.trigger(); await vi.advanceTimersByTimeAsync(1000)
  expect(results).toEqual(["b"])
})

it("skips unchanged exports", async () => {
  const post = vi.fn(async () => ({}))
  const loop = createCheckLoop({ exportCircuit: () => "same", post, onResult: () => {}, onError: () => {}, debounceMs: 0 })
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  expect(post).toHaveBeenCalledTimes(1)
})

it("debounces bursts", async () => {
  let n = 0
  const post = vi.fn(async () => ({}))
  const loop = createCheckLoop({ exportCircuit: () => String(n++), post, onResult: () => {}, onError: () => {} })
  for (let i = 0; i < 10; i++) { loop.trigger(); await vi.advanceTimersByTimeAsync(20) }
  await vi.advanceTimersByTimeAsync(400)
  expect(post).toHaveBeenCalledTimes(1)
})

// markers.test.ts
const SVG = '<svg xmlns="http://www.w3.org/2000/svg"><g transform="translate(-9,-40)"><path d="M 96 224 L 96 177"/></g></svg>'
const ISSUE = { code: "LED_NO_RESISTOR", severity: "error", components: ["D1"], nodes: [], message: "D1 has no resistor", coords: [[224, 160]] }

it("puts circles inside the first g", () => {
  const g = new DOMParser().parseFromString(addMarkers(SVG, [ISSUE]), "image/svg+xml").querySelector("g")!
  expect(g.querySelectorAll("circle")).toHaveLength(1)
  expect(g.querySelector("circle")!.getAttribute("cx")).toBe("224")
})

it("returns non-svg input unchanged", () => {
  expect(addMarkers("not svg", [ISSUE])).toBe("not svg")
})
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement** the four files and wire them into `App.tsx`.
- [ ] **Step 4: Write the e2e test** `tests/e2e/test_live_check.py` (marker `e2e`).
  - When the `BASE_URL` environment variable is set, test against that URL and start nothing. Task 12 uses this for the public deploy.
  - Otherwise, first run `npm --prefix web run build`. Then start uvicorn and `vite preview` on free ports. The sim worker is optional.
  - On load, the default gallery circuit shows a list item for `LED_NO_RESISTOR` **within 1 s** of `waitForSim` resolving. Match on the message text `rules.py` uses.
  - The snapshot image's decoded SVG contains exactly one `<circle`.
  - Selecting `LED with resistor` empties the list to `No problems found.` within 1 s.
  - With the sim worker stopped, the sim-off note appears and the LED issue still shows.
- [ ] **Step 5: Run** `npm --prefix web test` and `uv run pytest -m e2e -v`. Expected: all pass.
- [ ] **Step 6: Manual check.** In the dev server, open `LED with resistor`, delete the resistor by hand, and confirm the marker appears on the LED within about a second. Put the observed time in the commit message.
- [ ] **Step 7: Commit** `git add -A && git commit -m "feat: live check loop with issue list and marked snapshot"`

---

### Task 12: Public check-only deploy on the Oracle VM

**Goal:** a public HTTPS URL where a stranger can draw and see the live check. No agent and no Postgres yet; Plan 3 adds them to this same deploy. This is the v1 deploy style from spec Q9: native services, and only the sim-worker in a container.

**Files:**
- Create:
  - `deploy/Caddyfile`
  - `deploy/systemd/circuit-sketcher-api.service`
  - `deploy/deploy.sh`: runs on the owner's PC and drives the VM over SSH.
  - `deploy/bootstrap.sh`: one-time VM setup, idempotent.
  - `deploy/README.md`: owner steps and the rollback command.
  - `docs/design-notes/deploy-baseline.md`
- Modify: `docker-compose.yml`, only if needed so the sim-worker publishes on `127.0.0.1:8001` and nowhere else.

**Owner-only steps.** The implementer does not do these. Ask the owner, wait, and continue when they confirm.
1. Create the Oracle Always Free account and an Ampere A1 VM with Ubuntu 24.04 arm64. If A1 capacity is sold out in the home region, retry later or pick another availability domain. Report the outcome; do not switch to a paid shape.
2. In the VCN security list, open ingress TCP 80 and 443. SSH stays restricted to the owner's IP.
3. Register a DuckDNS subdomain and point it at the VM's public IP.
4. Add the VM to `~/.ssh/config` as host `cs-vm`.
5. Put `SITE_HOST=<name>.duckdns.org` and `SIM_WORKER_URL=http://127.0.0.1:8001` into `/etc/circuit-sketcher/env` on the VM, mode 0640, owned by `root:circuit`. It holds no secrets yet.

**`bootstrap.sh`** (run once with `ssh cs-vm 'sudo bash -s' < deploy/bootstrap.sh`):
- Installs Caddy (official apt repo), Docker Engine with the compose plugin, Node 20, `uv`, Python 3.12 and git.
- Creates system user `circuit` with no login shell, plus `/srv/circuit-sketcher/{releases,web}`.
- Opens 80 and 443 in the VM's own iptables rules. Oracle's Ubuntu images ship with REJECT rules that block them even when the security list allows them. Persist with `netfilter-persistent save`.
- Installs the systemd unit and the Caddyfile, then enables both.
- Safe to run twice: a second run changes nothing and exits 0.

**`circuit-sketcher-api.service`:**
- `User=circuit`, `EnvironmentFile=/etc/circuit-sketcher/env`, `WorkingDirectory=/srv/circuit-sketcher/current`.
- `ExecStart=/srv/circuit-sketcher/current/.venv/bin/uvicorn circuit_sketcher.api.app:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1`
- Hardening: `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`, `Restart=on-failure`.

**`Caddyfile`:**
- A `{$SITE_HOST}` site block with automatic Let's Encrypt TLS and `encode zstd gzip`.
- `handle /api/*` reverse-proxies to `127.0.0.1:8000`.
- `handle` serves `/srv/circuit-sketcher/web` with `file_server` and `try_files {path} /index.html`.
- Headers: `X-Content-Type-Options nosniff`, `Referrer-Policy strict-origin-when-cross-origin`.
- `Content-Security-Policy-Report-Only` with `default-src 'self'; frame-ancestors 'self'; img-src 'self' data:`. Report-only because CircuitJS's needs are not yet known. Record any violations seen in the browser console in `deploy/README.md`; Plan 3 switches to enforcing.

**`deploy.sh <git-ref>`:**
1. `git archive <ref>` piped over SSH into `/srv/circuit-sketcher/releases/<short-sha>/`. Nothing is pushed to GitHub.
2. On the VM, in that folder:
   - `uv sync --frozen --no-dev`;
   - `scripts/build_circuitjs.py`, skipped when `third_party/circuitjs/VERSION` matches the previous release, in which case the earlier build is copied;
   - `npm ci` and `npm run build` in `web/`.
3. `docker compose up -d --build sim-worker`.
4. Point the `/srv/circuit-sketcher/current` symlink at the new release, copy `web/dist/` into `/srv/circuit-sketcher/web/`, and restart the API unit.
5. Smoke check from the VM:
   - `curl -fsS https://$SITE_HOST/api/health`;
   - one `POST /api/check` with `led_no_resistor.xml` must contain `LED_NO_RESISTOR`.

   If either fails, point the symlink back, restart, and exit non-zero.
6. Print the time each step took.

Rollback is `deploy.sh <previous-ref>`. Keep the last 3 releases and delete older ones.

- [ ] **Step 1: Write the failing proxy-IP test.** In `tests/test_api_check.py`, add `test_rate_limit_keys_on_forwarded_client`. With `TestClient` and `X-Forwarded-For` set to two different IPs, run 9 calls from each. Expect 429 for both, which shows they are counted separately. Behind Caddy, every request comes from 127.0.0.1, so without this a single user would rate-limit everyone.
- [ ] **Step 2: Run** `uv run pytest tests/test_api_check.py -v`. Expected: FAIL if the limiter does not see the forwarded address.
- [ ] **Step 3: Implement.**
  - Key the limiter on `request.client.host`. With `--proxy-headers --forwarded-allow-ips 127.0.0.1`, uvicorn fills it from `X-Forwarded-For` only when the request came from Caddy.
  - Start `TestClient` with the same proxy settings, using uvicorn's `ProxyHeadersMiddleware` with `trusted_hosts=["127.0.0.1", "testclient"]`, so the test exercises the production path.
  - Add a second test: `X-Forwarded-For` from an untrusted client is ignored.
- [ ] **Step 4: Write the `deploy/` files.** Run `shellcheck` on both scripts if it is installed; otherwise run `bash -n`.
- [ ] **Step 5: Owner steps 1 to 5.** Stop and ask. Do not continue until the owner confirms `ssh cs-vm true` works.
- [ ] **Step 6: Bootstrap.** Run it twice; the second run changes nothing.
- [ ] **Step 7: Deploy.** Run `deploy/deploy.sh HEAD`. Expected: the smoke check passes. Then run the e2e suite against the public URL with `BASE_URL=https://<name>.duckdns.org uv run pytest -m e2e tests/e2e/test_live_check.py -v`. The sim-off case is skipped when `BASE_URL` is set.
- [ ] **Step 8: Check the exposure.** From the owner's PC, `nmap -Pn -p 1-10000 <name>.duckdns.org` shows only 22, 80 and 443 open. Ports 8000 and 8001 do not answer.
- [ ] **Step 9: Test a rollback.** Deploy any earlier commit, then deploy `HEAD` again. Both pass the smoke check.
- [ ] **Step 10: Record the baseline** in `docs/design-notes/deploy-baseline.md`, as a table with one column, "v0 (check only, native)". Rows:
  - steps the owner runs by hand;
  - fresh-VM setup time;
  - deploy time;
  - rollback time;
  - idle RAM used by the API, Caddy and the sim-worker (`systemctl status`, `docker stats`).

  Week 9 adds a v1 column and v2 adds its own.
- [ ] **Step 11: Commit** `git add -A && git commit -m "deploy: public check-only app on Oracle VM, native services"`

---

## Exit criteria for Plan 2 (design week 2)

- These all pass:
  - `uv run pytest -q`
  - `uv run pytest -m integration -v` (with the worker up)
  - `uv run pytest -m e2e -v`
  - `npm --prefix web test`
- The corpus round trip passes for every fully supported upstream example, and its summary is in `docs/spikes/circuitjs-api.md`.
- Drawing an LED without a resistor shows the issue and a marker within 1 s (an e2e assertion).
- The CircuitJS build comes from the pinned ref with only the recorded patch.
- The About page shows the GPL notice.
- No CircuitJS source and no upstream example is committed.
- `docs/rulings.md` exists, `day1.md` links to it, and the design doc records the photo cut.
- `https://<name>.duckdns.org` serves the app. The e2e live-check test passes against it, only ports 22, 80 and 443 answer, and a rollback has been tested.
- `docs/design-notes/deploy-baseline.md` holds the v0 column.
- Branch `plan-2-circuitjs-bridge` is ready for review. Nothing is pushed to GitHub. The VM receives code via `git archive` over SSH.

## Deferred to later plans

- Pinned dependency versions (Plan 3, with the v1 native deploy).
- Postgres, `backup.sh`, an enforcing CSP and moving the rate limit to Caddy (Plan 3, on the Task 12 deploy).
- Worker image digest and full containerization (v2, after the Docker course; spec Q9).
- Config only through environment variables starts now: no code in this plan may hard-code a host, port or path that differs between local, v1 and v2.
- `push_rule_faults` update and remove (Plan 5).
