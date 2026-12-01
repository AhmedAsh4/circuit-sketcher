# Plan 1: Circuit Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tested Python core that validates circuit JSON, finds rule problems, builds safe SPICE netlists, simulates them in a locked-down ngspice worker, scores spec targets, and ships a 50-example fault dataset to LangSmith with code evaluators. Plus two written spike results (CircuitJS API, photo gate).

**Architecture:** Pure-function core in `src/circuit_sketcher/circuit/` (no I/O), a thin HTTP client in `sim/`, and a separate `sim-worker` container that only accepts allow-listed netlist lines. Evals live in `evals/` and import the core. Nothing in this plan calls an LLM except the photo-gate spike.

**Tech Stack:** Python 3.12, uv, pydantic v2, pytest, httpx, FastAPI (worker only), ngspice (Debian package, arm64 and amd64), Docker Compose, langsmith SDK, networkx (photo-gate matcher), google-genai (spike B only).

**Spec:** `docs/superpowers/specs/2026-12-01-circuit-sketcher-design.md` (sections 6, 7.4, 8, 14, 15 are the ones this plan implements).

**Roadmap (later plans, written after this one lands):** Plan 2 CircuitJS bridge, `/check`, highlight UI. Plan 3 graph + arm 1 + deploy + replays. Plan 4 auth, quotas, time travel, Store, thread lock, MCP. Plan 5 arm 2 deepagents. Plan 6 arm 3 + benchmark + router. Plan 7 monitoring and online evals. Plan 8 photo path (gated). Plan 9 launch.

## Global Constraints

- Python `>=3.12`, managed with `uv`; tests with `pytest`; models with pydantic v2.
- Units are SI floats in `params`. Engineering strings are accepted only through `units.parse_value()`.
- Ground node is the string `"0"`.
- Component IDs match `^[A-Z]{1,3}[0-9]{1,3}$`. Node names match `^[a-z0-9_]{1,24}$`.
- The model never writes netlists. Netlists contain no `.control` block. The worker rejects any line not on its allow list.
- Sim worker: no secrets in its environment, no internet egress (internal Docker network), read-only root filesystem, tmpfs work dir, 10 s wall clock per simulation, CPU and memory limits.
- All Docker images must build for `linux/arm64` (Oracle Ampere VM) and `linux/amd64` (dev).
- Repo license MIT.
- No em dashes in user-facing strings (issue messages, docs written by this plan).

## Review Focus

1. **"1M" in a value field.** Users mean mega; SPICE means milli. Expect `parse_value("1M") == 1e6`, `parse_value("1m") == 1e-3`, `parse_value("1meg") == 1e6`. Pinned in Task 2.
2. **A spec the circuit cannot be measured against** (AC cutoff with no AC source, current target on a missing component). Expect a `SpecError` with a plain message before any simulation, not an ngspice failure. Pinned in Task 7.
3. **ngspice that never converges or hangs.** Expect the worker to answer within the 10 s timeout with `ok=false` and an error string, and the client to raise `SimError`, never a 500 or a hang. Pinned in Task 6.
4. **Injection through values or names** (`"r": "1k\n.control"`, a NaN, an id like `R1 0 x`). Expect schema rejection; and expect the worker to reject `.control`, `.include`, `.lib`, `.exec` even if a netlist somehow contains them. Pinned in Tasks 3 and 6.
5. **Islands not connected to ground** (a part wired only to itself, or a sub-circuit with no path to `"0"`). Expect `FLOATING_NODE` for every node in the island. Pinned in Task 8.

---

### Task 0: Day-1 verification record (manual, no code)

**Files:**
- Create: `docs/verify/day1.md`

- [ ] **Step 1: LangSmith free plan.** Sign in on the Developer plan. For each of: online evaluators, alerts, annotation queues, evaluator alignment ("Create from labeled data" / "Align Evaluator"), write `available` or `not available` with a screenshot path.
- [ ] **Step 2: Model quotas and terms.** Record the current Gemini free-tier limits (RPM, RPD, TPM) for the Flash model you will use, the data-use statement, and the Groq free-tier limits plus which Groq model accepts images.
- [ ] **Step 3: Dataset licenses.** For CGHD, Sketch2Sim, CircuitFormer and Masala-CHAI, record the license text and URL, whether netlists are included, and how many samples have netlists (CGHD).
- [ ] **Step 4: LangSmith trace overage price** from langchain.com/pricing.
- [ ] **Step 5: Commit** (after Task 1 has created the repo): `git add docs/verify/day1.md && git commit -m "docs: day-1 verification record"`

Exit: every line in the file has a value; anything `not available` is copied into the "Open items" list at the bottom of the file.

---

### Task 1: Repo skeleton

**Files:**
- Create: `pyproject.toml`, `LICENSE` (MIT), `README.md` (one paragraph + "work in progress"), `.gitignore` (Python, `.env`, `.venv`, `evals/data/`), `.env.example` (`SIM_WORKER_URL=http://localhost:8001`, `LANGSMITH_API_KEY=`, `GEMINI_API_KEY=`), `src/circuit_sketcher/__init__.py`, `tests/test_smoke.py`

**Interfaces:**
- Produces: importable package `circuit_sketcher`; pytest markers `integration` (needs the sim worker) and `network` (needs internet/API keys), both deselected by default via `addopts = "-m 'not integration and not network'"`.

- [ ] **Step 1: `git init` in `F:\circuit-sketcher`** (the design doc and this plan are already in `docs/`).
- [ ] **Step 2: Write `tests/test_smoke.py`**

```python
def test_package_imports():
    import circuit_sketcher
    assert circuit_sketcher.__name__ == "circuit_sketcher"
```

- [ ] **Step 3: Create `pyproject.toml`** with project name `circuit-sketcher`, `requires-python = ">=3.12"`, src layout, deps `pydantic>=2`, `httpx`; dev group `pytest`; optional group `evals` with `langsmith`, `networkx`, `google-genai`; the two markers and `addopts` above.
- [ ] **Step 4: Run** `uv sync --all-groups` then `uv run pytest -v`. Expected: `1 passed`.
- [ ] **Step 5: Commit** `git add -A && git commit -m "chore: repo skeleton"`

---

### Task 2: Engineering-value parser

**Files:**
- Create: `src/circuit_sketcher/circuit/__init__.py`, `src/circuit_sketcher/circuit/units.py`
- Test: `tests/test_units.py`

**Interfaces:**
- Produces: `parse_value(v: str | int | float) -> float` (raises `ValueError`), `format_value(v: float, unit: str = "") -> str` (for display: `4700.0, "Ω"` gives `"4.7kΩ"`).

- [ ] **Step 1: Write the failing tests**

```python
import math, pytest
from circuit_sketcher.circuit.units import parse_value, format_value

@pytest.mark.parametrize("s,expected", [
    ("4k7", 4700.0), ("4.7k", 4700.0), ("10k", 1e4), ("159n", 159e-9),
    ("2.2u", 2.2e-6), ("2.2µ", 2.2e-6), ("100p", 100e-12), ("1m", 1e-3),
    ("1M", 1e6), ("1meg", 1e6), ("1MEG", 1e6), ("1G", 1e9), ("1.5", 1.5),
    ("1e-3", 1e-3), ("0", 0.0), (" 10k ", 1e4), ("10kΩ", 1e4), ("1uF", 1e-6),
    (470, 470.0), (0.5, 0.5),
])
def test_parse_value(s, expected):
    assert math.isclose(parse_value(s), expected, rel_tol=1e-12)

@pytest.mark.parametrize("bad", ["", "abc", "1k2k", "nan", "inf", float("nan"), float("inf"), "1..2", "k"])
def test_parse_value_rejects(bad):
    with pytest.raises(ValueError):
        parse_value(bad)

def test_format_value():
    assert format_value(4700.0, "Ω") == "4.7kΩ"
    assert format_value(159e-9, "F") == "159nF"
    assert format_value(1e6, "Ω") == "1MΩ"
```

- [ ] **Step 2: Run** `uv run pytest tests/test_units.py -v`. Expected: FAIL (module not found).
- [ ] **Step 3: Implement** in `units.py`. Prefix table: `p 1e-12, n 1e-9, u/µ 1e-6, m 1e-3, k 1e3, M 1e6, meg/MEG 1e6, G 1e9`, case-sensitive except `meg`. The "4k7" form means the prefix letter replaces the decimal point. Trailing unit letters `Ω`, `ohm`, `F`, `H`, `V`, `A`, `Hz` are stripped before parsing. Reject non-finite results.
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: engineering value parser"`

---

### Task 3: Circuit schema

**Files:**
- Create: `src/circuit_sketcher/circuit/schema.py`, `tests/conftest.py`
- Test: `tests/test_schema.py`

**Interfaces:**
- Consumes: `parse_value` (Task 2).
- Produces (all pydantic v2, frozen):
  - `Kind = Literal["resistor","capacitor","inductor","vsource","isource","diode","led","npn","pnp","opamp","timer555","switch"]`
  - `PINS: dict[Kind, tuple[str, ...]]` = resistor/capacitor/inductor/switch `("a","b")`; vsource/isource `("p","n")`; diode/led `("a","k")`; npn/pnp `("c","b","e")`; opamp `("inp","inn","out","vcc","vee")`; timer555 `("gnd","trig","out","reset","ctrl","thr","dis","vcc")`.
  - `REQUIRED_PARAMS: dict[Kind, tuple[str, ...]]` = resistor `("r",)`, capacitor `("c",)`, inductor `("l",)`, led `("vf","if_max")`, everything else `()`. vsource must have at least one of `dc`, `ac`, `sine`, `pulse`; isource requires `dc`.
  - `Rating(power_w: float | None, voltage_v: float | None, current_a: float | None)`
  - `Box(x1: int, y1: int, x2: int, y2: int)`
  - `Component(id: str, kind: Kind, pins: dict[str, str], params: dict[str, float | str | bool | dict], tolerance: float | None, rating: Rating | None)`
  - `Circuit(schema_version: Literal[1], title: str = "", components: tuple[Component, ...], layout: dict[str, Box] = {}, unsupported: tuple[str, ...] = (), spec: Spec | None = None)` with `nodes() -> set[str]` and `component(id) -> Component`.
  - Spec targets (discriminated on `kind`): `DcVoltage(node, target, tol)`, `Current(component, target, tol)`, `AcCutoff(in_node, out_node, target_hz, tol, response: Literal["lowpass","highpass"]="lowpass")`, `GainDb(in_node, out_node, freq_hz, target_db, tol_db)`, `Frequency(node, target_hz, tol)`, `DutyCycle(node, target, tol)`, `PowerMargin(component, min_ratio)`; `Spec(targets: tuple[Target, ...])`. `tol` is relative except `tol_db` and DutyCycle's `tol` (absolute).
  - `Issue(code: str, severity: Literal["error","warning"], components: tuple[str, ...], nodes: tuple[str, ...], message: str, coords: tuple[tuple[int,int], ...] = ())`
  - Test fixtures in `tests/conftest.py`: `LED` dict, `led_circuit` (validated `LED`), `make(rows)` building a `Circuit` from `(id, kind, pins, params)` tuples, `fixture_text(name)` reading `tests/fixtures/<name>`.

- [ ] **Step 1: Write `tests/conftest.py` and the failing tests**

```python
import pytest
from pydantic import ValidationError
from circuit_sketcher.circuit.schema import Circuit
from tests.conftest import LED

def test_valid_circuit_normalizes_values():
    c = Circuit.model_validate(LED)
    assert c.component("R1").params["r"] == 470.0
    assert c.nodes() == {"vcc", "n1", "0"}

@pytest.mark.parametrize("mutate,field", [
    (lambda d: d["components"][1].update(id="r1"), "id"),
    (lambda d: d["components"][1].update(id="R1 0 x"), "id"),
    (lambda d: d["components"][1]["pins"].update(b="N1"), "pins"),
    (lambda d: d["components"][1]["pins"].update(b="n1\n.control"), "pins"),
    (lambda d: d["components"][1]["params"].update(r="1k\n.control"), "params"),
    (lambda d: d["components"][1]["params"].update(r=float("nan")), "params"),
    (lambda d: d["components"][1]["params"].update(r=-5), "params"),
    (lambda d: d["components"][1]["params"].pop("r"), "params"),
    (lambda d: d["components"][1]["pins"].pop("b"), "pins"),
    (lambda d: d["components"][1].update(kind="memristor"), "kind"),
    (lambda d: d["components"][2].update(id="R1"), "duplicate"),
    (lambda d: d["components"][0]["params"].clear(), "vsource"),
])
def test_invalid_circuits_rejected(mutate, field):
    import copy
    d = copy.deepcopy(LED); mutate(d)
    with pytest.raises(ValidationError) as e:
        Circuit.model_validate(d)
    assert field in str(e.value).lower()
```

where `LED` is:

```python
LED = {"schema_version": 1, "components": [
    {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 9}},
    {"id": "R1", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": "470"}},
    {"id": "D1", "kind": "led", "pins": {"a": "n1", "k": "0"}, "params": {"vf": 2.0, "if_max": 0.02}},
]}
```

- [ ] **Step 2: Run** `uv run pytest tests/test_schema.py -v`. Expected: FAIL (import error).
- [ ] **Step 3: Implement** `schema.py`. Numeric params go through `parse_value`. `r`, `c`, `l` must be `> 0`. Extra pin names are rejected. The model validator checks unique IDs and names the duplicate in the message (the test looks for "duplicate").
- [ ] **Step 4: Run.** Expected: all pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: circuit schema with strict validation"`

---

### Task 4: Typed edit operations

**Files:**
- Create: `src/circuit_sketcher/circuit/edits.py`
- Test: `tests/test_edits.py`

**Interfaces:**
- Consumes: `Circuit`, `Component` (Task 3).
- Produces: `EditOp` discriminated union on `op`: `AddComponent(component: Component)`, `RemoveComponent(component: str)`, `SetParam(component: str, param: str, value: float | str)`, `ReconnectPin(component: str, pin: str, node: str)`; `apply_edits(c: Circuit, ops: Sequence[EditOp]) -> Circuit` (returns a new validated circuit, never mutates; raises `EditError(op_index: int, reason: str)`).

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from circuit_sketcher.circuit.edits import apply_edits, AddComponent, SetParam, ReconnectPin, RemoveComponent, EditError

def test_add_resistor_and_reconnect(led_circuit):
    new = apply_edits(led_circuit, [
        RemoveComponent(component="R1"),
        AddComponent(component={"id": "R2", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": "1k"}}),
    ])
    assert new.component("R2").params["r"] == 1000.0
    assert "R1" not in {c.id for c in new.components}
    assert "R1" in {c.id for c in led_circuit.components}  # original untouched

def test_set_param_parses_value(led_circuit):
    assert apply_edits(led_circuit, [SetParam(component="R1", param="r", value="4k7")]).component("R1").params["r"] == 4700.0

def test_errors_name_the_op(led_circuit):
    with pytest.raises(EditError) as e:
        apply_edits(led_circuit, [SetParam(component="R1", param="r", value="1k"), ReconnectPin(component="X9", pin="a", node="n1")])
    assert e.value.op_index == 1

def test_invalid_result_rejected(led_circuit):
    with pytest.raises(EditError):
        apply_edits(led_circuit, [SetParam(component="R1", param="r", value=-1)])
```

- [ ] **Step 2: Run** `uv run pytest tests/test_edits.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** by building a new components tuple per op and re-validating with `Circuit.model_validate`. A `ValidationError` raised while applying op `i` becomes `EditError(i, str(err))`.
- [ ] **Step 4: Run.** Expected: pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: typed edit operations"`

---

### Task 5: Netlist builder

**Files:**
- Create: `src/circuit_sketcher/circuit/netlist.py`
- Test: `tests/test_netlist.py`

**Interfaces:**
- Consumes: `Circuit` (Task 3).
- Produces: `Op()`, `Ac(fstart: float = 1.0, fstop: float = 1e7, points_per_decade: int = 50)`, `Tran(step: float, stop: float)`; `Analysis = Op | Ac | Tran`; `build_netlist(c: Circuit, analyses: Sequence[Analysis]) -> str`; `spice_name(component_id: str, kind: Kind) -> str`; `UnsupportedInSim(Exception)`.

Decisions the implementer cannot make alone:
- SPICE element names: `R_<id>`, `C_<id>`, `L_<id>`, `V_<id>`, `I_<id>`, `D_<id>` (diode and led), `Q_<id>` (npn, pnp), `XU_<id>` (opamp). A switch is `R_<id>` of `1e-3` when `params["closed"]` is true, else `1e9`.
- vsource: `dc` gives `DC <v>`; `ac` gives `AC <mag>`; `sine` dict `{offset, amp, freq}` gives `SIN(offset amp freq)`; `pulse` dict `{v1, v2, td, tr, tf, pw, per}` gives `PULSE(...)`.
- LED model per component: `.model LED_<id> D(IS=1e-22 N=<n> RS=2)` with `n = vf / (0.025852 * ln(0.01 / 1e-22))`, so vf is hit at 10 mA. Diode: `.model DIODE D(IS=1e-14 N=1.0 RS=0.1)`.
- npn and pnp: `.model QNPN NPN(IS=1e-14 BF=200 VAF=100)` and `.model QPNP PNP(IS=1e-14 BF=200 VAF=100)`.
- Op-amp subcircuit, emitted once if used. Pins in order `inp inn out vcc vee`:
  ```
  .subckt OPAMP inp inn out vcc vee
  B1 int 0 V = max(min(1e5*(V(inp)-V(inn)), V(vcc)-0.1), V(vee)+0.1)
  R1 int out 10
  Rin inp inn 1e12
  .ends OPAMP
  ```
- `timer555` raises `UnsupportedInSim("timer555")` until a later plan adds a model.
- Output: first line `* circuit-sketcher`. Then elements in component order, models, analyses (`.op`; `.ac dec <ppd> <fstart> <fstop>`; `.tran <step> <stop>`), then `.save all` plus `@d_<id>[id]` for every D, `@r_<id>[i]` for every R, `@q_<id>[ic]` for every Q (lowercase), then `.end`. Numbers formatted with `repr(float)`. Never emit `.control`, `.include`, `.lib`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from circuit_sketcher.circuit.netlist import build_netlist, Op, Ac, Tran, UnsupportedInSim

def test_led_netlist_lines(led_circuit):
    lines = build_netlist(led_circuit, [Op()]).splitlines()
    assert lines[0] == "* circuit-sketcher"
    assert "V_V1 vcc 0 DC 9.0" in lines
    assert "R_R1 vcc n1 470.0" in lines
    assert "D_D1 n1 0 LED_D1" in lines
    assert any(l.startswith(".model LED_D1 D(IS=1e-22 N=1.679") for l in lines)  # 2.0 / (0.025852 * ln(1e20))
    assert ".op" in lines and lines[-1] == ".end"
    assert ".save all @d_d1[id] @r_r1[i]" in lines

def test_never_emits_dangerous_cards(led_circuit):
    n = build_netlist(led_circuit, [Op(), Ac(), Tran(step=1e-6, stop=1e-3)]).lower()
    for bad in (".control", ".include", ".lib", ".exec", ".endc"):
        assert bad not in n

def test_ac_card(led_circuit):
    assert ".ac dec 50 1.0 10000000.0" in build_netlist(led_circuit, [Ac()]).splitlines()

def test_timer555_unsupported(make):
    pins = dict.fromkeys(("trig","out","reset","ctrl","thr","dis","vcc"), "n1") | {"gnd": "0"}
    with pytest.raises(UnsupportedInSim):
        build_netlist(make([("U1", "timer555", pins, {})]), [Op()])
```

- [ ] **Step 2: Run** `uv run pytest tests/test_netlist.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `netlist.py` per the decisions above. Node names pass through unchanged; the schema already guarantees they're safe.
- [ ] **Step 4: Run.** Expected: pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: deterministic SPICE netlist builder"`

---

### Task 6: Sandboxed sim worker and client

**Files:**
- Create: `sim-worker/Dockerfile`, `sim-worker/server.py`, `sim-worker/validate.py` (copy), `sim-worker/spiceinit` (content: `set filetype=ascii`), `sim-worker/requirements.txt` (`fastapi`, `uvicorn`), `docker-compose.yml`, `docker-compose.dev.yml`, `src/circuit_sketcher/sim/__init__.py`, `src/circuit_sketcher/sim/client.py`, `src/circuit_sketcher/sim/validate.py`
- Test: `tests/test_netlist_allowlist.py`, `tests/test_sim_integration.py` (marker `integration`)

**Interfaces:**
- Consumes: `build_netlist`, `Analysis` (Task 5).
- Produces: `validate_netlist(text: str) -> None`, which raises `ValueError` naming the line number. The worker holds a vendored copy, and a test keeps the two copies byte-identical. HTTP `POST /simulate {"netlist": str}` returns `{"ok": bool, "raw": str | null, "log": str, "error": str | null}`. Client: `run_netlist(netlist: str, timeout_s: float = 12.0) -> str` returns raw text or raises `SimError(message, log)`. Base URL comes from env `SIM_WORKER_URL`.

Decisions:
- Allow list (case-insensitive, after stripping): empty lines; lines starting with `*`; element lines whose first letter is one of `R C L V I D Q B X E G F H`; dot cards `.model .subckt .ends .op .ac .tran .dc .save .end .param`. Everything else is rejected, including `.control`, `.endc`, `.include`, `.inc`, `.lib`, `.exec`, `.option`/`.options`, and any line containing a backtick or `$(`.
- Worker: validate first, write the netlist to `/work/<uuid>.cir` (tmpfs), run `ngspice -b -r /work/<uuid>.raw /work/<uuid>.cir` with `SPICE_INIT` pointing at the bundled `spiceinit`, `subprocess.run(timeout=10)`. On timeout, kill and return `ok=false, error="timeout after 10 s"`. Delete both files afterwards in all cases.
- Dockerfile: `python:3.12-slim`, `apt-get install -y --no-install-recommends ngspice`, non-root user, `uvicorn server:app --host 0.0.0.0 --port 8001`.
- `docker-compose.yml`: service `sim-worker` on network `simnet` with `internal: true`; `read_only: true`; `tmpfs: ["/work"]`; `cpus: "1.0"`; `mem_limit: 512m`; `pids_limit: 64`; no `env_file`. `docker-compose.dev.yml` adds a second, non-internal network and publishes `127.0.0.1:8001:8001` for local tests only.

- [ ] **Step 1: Write allow-list tests**

```python
import pytest
from pathlib import Path
from circuit_sketcher.sim.validate import validate_netlist
from circuit_sketcher.circuit.netlist import build_netlist, Op, Ac

def test_builder_output_passes(led_circuit):
    validate_netlist(build_netlist(led_circuit, [Op(), Ac()]))

@pytest.mark.parametrize("line", [".control", ".endc", ".include /etc/passwd", ".lib x", ".exec", ".options x",
                                  "shell rm -rf /", "R1 a b `x`", "R1 a b $(x)", ".CONTROL"])
def test_rejects(line):
    with pytest.raises(ValueError, match="line 2"):
        validate_netlist(f"* t\n{line}\n.end")

def test_worker_copy_identical():
    root = Path(__file__).parents[1]
    assert (root / "src/circuit_sketcher/sim/validate.py").read_bytes() == (root / "sim-worker/validate.py").read_bytes()
```

- [ ] **Step 2: Write integration tests** in `tests/test_sim_integration.py`, all marked `@pytest.mark.integration`:
  - `test_led_op_runs`: `run_netlist(build_netlist(led_circuit, [Op()]))` returns text containing `Plotname:`.
  - `test_nonconverging_returns_error_fast`: two ideal sources in parallel at different voltages (`V1 a 0 DC 1`, `V2 a 0 DC 2`, `R1 a 0 1k`) raises `SimError`, and the call returns in under 12 s (assert elapsed time).
  - `test_worker_rejects_control`: raw `httpx.post` of `{"netlist": "* t\n.control\nshell ls\n.endc\n.end"}` returns `ok=false` and `"line 2"` in `error`.
- [ ] **Step 3: Run** `uv run pytest tests/test_netlist_allowlist.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement** `validate.py`, copy it to `sim-worker/validate.py`, then write `server.py`, `Dockerfile`, both compose files and `client.py`.
- [ ] **Step 5: Run** `uv run pytest -v`. Expected: all unit tests pass.
- [ ] **Step 6: Run** `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build sim-worker` then `uv run pytest -m integration -v`. Expected: 3 passed.
- [ ] **Step 7: Verify isolation** using the production compose file only (`docker compose up -d sim-worker`). Then run `docker compose exec sim-worker python -c "import urllib.request; urllib.request.urlopen('https://example.com', timeout=3)"`. Expected: fails with a network error. Then `docker compose exec sim-worker env`: no variable containing `KEY` or `TOKEN`.
- [ ] **Step 8: Verify arm64 build.** Run `docker buildx build --platform linux/arm64 sim-worker`. Expected: success.
- [ ] **Step 9: Commit** `git add -A && git commit -m "feat: sandboxed ngspice worker and client"`

---

### Task 7: Raw-file parser and spec measurements

**Files:**
- Create: `src/circuit_sketcher/sim/parse.py`, `src/circuit_sketcher/circuit/specs.py`, `tests/fixtures/rc_ac.raw`, `tests/fixtures/led_op.raw`, `tests/fixtures/astable_tran.raw`
- Modify: `src/circuit_sketcher/sim/client.py` (add `simulate`)
- Test: `tests/test_parse.py`, `tests/test_specs.py`

**Interfaces:**
- Consumes: `run_netlist`, `build_netlist`, analyses, spec target models.
- Produces:
  - `Plot(name: str, complex: bool, variables: tuple[str, ...], data: dict[str, list[complex]])`; `parse_raw_ascii(text: str) -> list[Plot]`
  - `SimResult(op: dict[str, float] | None, ac: Plot | None, tran: Plot | None)`; `sim_result(plots: list[Plot]) -> SimResult` selects by plot name containing "Operating Point", "AC Analysis" or "Transient Analysis". `op` maps lower-cased variable names (`v(vcc)`, `@d_d1[id]`) to real values.
  - `SpecError(target_index: int, message: str)`; `analyses_for(c: Circuit, spec: Spec) -> list[Analysis]`
  - `TargetResult(kind: str, measured: float | None, target: float, passed: bool, detail: str)`; `evaluate_spec(c: Circuit, spec: Spec, r: SimResult) -> list[TargetResult]`
  - `simulate(c: Circuit, analyses: Sequence[Analysis]) -> SimResult` in `sim/client.py`
  - Fixtures in `conftest.py`: `rc_circuit` (R1 1k `in` to `out`, C1 159n `out` to `0`, V1 `in`/`0` with `ac: 1`), `led_circuit_rated` (LED circuit with R1 `rating.power_w = 0.25`).

Decisions:
- Raw ASCII format: blocks begin with `Title:`, then `Plotname:`, `Flags: real|complex`, `No. Variables: n`, `No. Points: m`, `Variables:` (n lines `\t<i>\t<name>\t<type>`), `Values:` then m points. Each point is an index line holding the first value, then n-1 lines. Complex values are `re,im`. Variable names are lower-cased on read.
- `analyses_for`: DcVoltage, Current and PowerMargin add `Op()`. AcCutoff and GainDb add `Ac()` and require a vsource with an `ac` param, else `SpecError(i, "AC target needs a source with an AC magnitude")`. Frequency and DutyCycle add `Tran(step=1/(target_hz*200), stop=20/target_hz)`. DutyCycle uses the Frequency target's `target_hz` if one exists, else `SpecError`. Every node and component a target references must exist, else `SpecError(i, "node 'x' is not in the circuit")` (or `"component 'X1' ..."`). Duplicate analyses are de-duplicated.
- AcCutoff: `g(f) = 20*log10(|V(out)/V(in)|)`, reference `g_ref = max(g)`. For lowpass, find the first frequency above `argmax` where `g <= g_ref - 3`. For highpass, find the last frequency below `argmax` where it crosses. Interpolate linearly in `(log10 f, dB)`. No crossing gives `measured=None, passed=False, detail="no -3 dB crossing in 1 Hz to 10 MHz"`.
- GainDb: `g` interpolated at `freq_hz`; pass if `abs(g - target_db) <= tol_db`.
- Current: diode/led from `@d_<id>[id]`, resistor from `@r_<id>[i]`, absolute value. PowerMargin: `rating.power_w / (|V(a)-V(b)| * |I|)`, and a missing rating gives `passed=False, detail="no power rating"`.
- Frequency and DutyCycle: use the last 50% of samples. Threshold = (max+min)/2. Frequency = 1 / mean period between rising crossings. Duty = mean high-time / period.
- `passed` for relative tol: `abs(measured-target) <= tol*abs(target)`.

- [ ] **Step 1: Capture fixtures.** With the worker running, save raw output for:
  - (a) `rc_circuit` with `Ac()`;
  - (b) the LED circuit with `Op()`;
  - (c) an op-amp astable with `Tran(step=1e-7, stop=5e-3)`: comparator with Rf 10k from `out` to `inn`, C 10n from `inn` to `0`, divider 10k/10k from `out` to `inp` to `0`, rails ±5 V; expected about 4.5 kHz.

  Store them under `tests/fixtures/`, so sim-free unit tests can run on them. Record the astable frequency the worker measured in a comment at the top of `test_specs.py`.
- [ ] **Step 2: Write the failing tests**

```python
import math, pytest
from circuit_sketcher.sim.parse import parse_raw_ascii, sim_result
from circuit_sketcher.circuit.specs import analyses_for, evaluate_spec, SpecError
from circuit_sketcher.circuit.schema import Spec, AcCutoff, Current, PowerMargin

def test_parse_ac(fixture_text):
    plots = parse_raw_ascii(fixture_text("rc_ac.raw"))
    assert plots[0].complex and "frequency" in plots[0].variables

def test_rc_cutoff_about_1khz(rc_circuit, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("rc_ac.raw")))
    [res] = evaluate_spec(rc_circuit, Spec(targets=(AcCutoff(in_node="in", out_node="out", target_hz=1000, tol=0.05),)), r)
    assert res.passed and math.isclose(res.measured, 1001, rel_tol=0.02)

def test_led_current_and_margin(led_circuit_rated, fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("led_op.raw")))
    res = evaluate_spec(led_circuit_rated, Spec(targets=(Current(component="D1", target=0.015, tol=0.1),
                                                          PowerMargin(component="R1", min_ratio=2.0))), r)
    assert 0.013 < res[0].measured < 0.016
    assert res[1].passed

def test_ac_target_without_ac_source_is_spec_error(led_circuit):
    with pytest.raises(SpecError, match="AC magnitude"):
        analyses_for(led_circuit, Spec(targets=(AcCutoff(in_node="vcc", out_node="n1", target_hz=1e3, tol=0.1),)))

def test_unknown_node_is_spec_error(rc_circuit):
    with pytest.raises(SpecError, match="'nope'"):
        analyses_for(rc_circuit, Spec(targets=(AcCutoff(in_node="nope", out_node="out", target_hz=1e3, tol=0.1),)))
```

Also add:
- `test_astable_frequency`: measured within 15% of the recorded frequency.
- `test_no_crossing`: a hand-built flat AC `Plot` gives `passed=False` and `measured=None`.

- [ ] **Step 3: Run** `uv run pytest tests/test_parse.py tests/test_specs.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement** `parse.py`, `specs.py` and `simulate()`.
- [ ] **Step 5: Add integration test `test_rc_end_to_end`:** `rc_circuit` with an `AcCutoff` target goes through `analyses_for`, `simulate` and `evaluate_spec`, and passes. Run unit tests, then `uv run pytest -m integration -v`. Expected: all pass.
- [ ] **Step 6: Commit** `git add -A && git commit -m "feat: raw parser and spec measurements"`

---

### Task 8: Rule checks

**Files:**
- Create: `src/circuit_sketcher/circuit/rules.py`
- Test: `tests/test_rules.py`

**Interfaces:**
- Consumes: `Circuit`, `Issue`, `SimResult.op` key format (`v(<node>)`, `@d_<id>[id]`, `@r_<id>[i]`).
- Produces: `check_rules(c: Circuit, op: dict[str, float] | None = None) -> list[Issue]`, sorted by (code, components). Rating rules run only when `op` is given.

Rule definitions:
- `NO_GROUND`: no pin is on `"0"`. One issue, no components.
- `FLOATING_NODE`: (a) every non-ground node with exactly one pin attached. (b) Every node in a connected island (graph of nodes linked by components) that does not contain `"0"`. One issue per node. Skip (b) when `NO_GROUND` fired.
- `SHORT_SOURCE`: a vsource whose `p` and `n` are the same node, or are joined by a path made only of inductors and closed switches.
- `LED_NO_RESISTOR`: an LED whose `{a, k}` node set equals the `{p, n}` set of some vsource, meaning it is directly across the source.
- `OVER_RATING_POWER`: a resistor with `rating.power_w` where `(V(a)-V(b))^2 / r > power_w`.
- `OVER_RATING_CURRENT`: an LED where `|I| > if_max`, current from `@d_<id>[id]`.
- `OVER_RATING_VOLTAGE`: a capacitor with `rating.voltage_v` where `|V(a)-V(b)| > voltage_v`.
- `OPAMP_INPUT_FLOATING`: an op-amp `inp` or `inn` node with exactly one pin attached. Reported instead of `FLOATING_NODE` for that node.
- `UNSUPPORTED_PART`: one issue per entry in `c.unsupported`, severity `warning`.
- `coords`: the midpoint of each named component's `layout` box when present.
- Messages are plain sentences naming parts, for example `"D1 is driven straight from V1 with no current-limiting resistor."`. No em dashes.

- [ ] **Step 1: Write the failing tests.** One test per code: a minimal circuit that triggers it, and the clean LED circuit triggers none.

```python
from circuit_sketcher.circuit.rules import check_rules

def codes(c, op=None): return [i.code for i in check_rules(c, op)]

def test_clean_led_has_no_issues(led_circuit):
    assert codes(led_circuit) == []

def test_led_across_source(make):
    c = make([("V1","vsource",{"p":"vcc","n":"0"},{"dc":9}), ("D1","led",{"a":"vcc","k":"0"},{"vf":2,"if_max":0.02})])
    [i] = check_rules(c)
    assert i.code == "LED_NO_RESISTOR" and i.components == ("D1",) and "V1" in i.message

def test_island_without_ground_flags_every_node(make):
    c = make([("V1","vsource",{"p":"vcc","n":"0"},{"dc":5}), ("R1","resistor",{"a":"vcc","b":"0"},{"r":1000}),
              ("R2","resistor",{"a":"x","b":"y"},{"r":1000}), ("R3","resistor",{"a":"y","b":"x"},{"r":1000})])
    assert sorted(i.nodes[0] for i in check_rules(c) if i.code == "FLOATING_NODE") == ["x", "y"]

def test_short_through_inductor(make):
    c = make([("V1","vsource",{"p":"a","n":"0"},{"dc":5}), ("L1","inductor",{"a":"a","b":"0"},{"l":1e-3})])
    assert "SHORT_SOURCE" in codes(c)

def test_power_rating_needs_op():
    from circuit_sketcher.circuit.schema import Circuit
    c = Circuit.model_validate({"schema_version": 1, "components": [
        {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"}, "params": {"dc": 9}},
        {"id": "R1", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"}, "params": {"r": 47}, "rating": {"power_w": 0.125}},
        {"id": "D1", "kind": "led", "pins": {"a": "n1", "k": "0"}, "params": {"vf": 2, "if_max": 0.02}}]})
    op = {"v(vcc)": 9.0, "v(n1)": 2.0, "@d_d1[id]": 0.149}
    assert "OVER_RATING_POWER" not in codes(c)
    assert {"OVER_RATING_POWER", "OVER_RATING_CURRENT"} <= set(codes(c, op))
```

Also cover `NO_GROUND`, the degree-1 `FLOATING_NODE`, `OVER_RATING_VOLTAGE`, `OPAMP_INPUT_FLOATING`, `UNSUPPORTED_PART`, and `coords` equal to the layout box midpoint.

- [ ] **Step 2: Run** `uv run pytest tests/test_rules.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `rules.py`. Build node adjacency once; find islands with BFS from `"0"`.
- [ ] **Step 4: Run.** Expected: pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: rule checks for nine issue codes"`

---

### Task 9: Fault generator and LangSmith dataset with code evaluators

**Files:**
- Create: `evals/__init__.py`, `evals/templates.py`, `evals/generators/__init__.py`, `evals/generators/faults.py`, `evals/evaluators/__init__.py`, `evals/evaluators/code.py`, `evals/push_rule_faults.py`, `evals/run_rules_baseline.py`
- Test: `tests/test_faults.py`, `tests/test_code_evaluators.py`

**Interfaces:**
- Consumes: `Circuit`, `apply_edits`, `check_rules`, `simulate`, `Op`.
- Produces:
  - `TEMPLATES: dict[str, Circuit]`: `led_driver` (9 V, 470 Ω rated 0.25 W, red LED vf 2.0, if_max 0.02), `divider` (12 V, 10k/4k7), `rc_lowpass` (1k, 159n, AC source), `rc_highpass` (159n, 1k, AC source), `noninverting` (op-amp, gain 11 from 10k/1k, rails ±12 V, input from a 0.1 V DC source).
  - `FaultExample(id: str, family: str, circuit: Circuit, expected_codes: tuple[str, ...], components: tuple[str, ...], needs_sim: bool)`
  - `generate_faults(n: int, seed: int) -> list[FaultExample]`. Deterministic, and IDs are `"<family>-<injector>-<k>"`. Injectors are applied with `apply_edits`:
    - `remove_series_resistor`: LED_NO_RESISTOR, led_driver only; removes R1 and reconnects the LED anode to `vcc`.
    - `detach_pin`: FLOATING_NODE; moves one passive pin to a new node `f<k>`.
    - `lift_ground`: NO_GROUND; renames every `"0"` pin to `gnd_lifted`.
    - `short_source`: SHORT_SOURCE; reconnects the source's `p` pin to its `n` node.
    - `overload_resistor`: OVER_RATING_POWER, `needs_sim=True`; `led_driver` and `divider` only. Divides every resistor's r by 1000 and sets the first resistor's `power_w` to 0.125. Both then dissipate several watts in that resistor.
    - `float_opamp_input`: OPAMP_INPUT_FLOATING; moves `inp` to a new node.

    Cycle over (template, applicable injector) pairs with the seeded RNG varying which component is hit and the value scale (x0.5 to x2 on unaffected parts), until `n` examples exist.
  - Evaluators (LangSmith function-evaluator style):
    - `detected_expected(outputs: dict, reference_outputs: dict) -> dict`: key `detected_expected`, score 1 when every expected code is among the codes in `outputs["issues"]`.
    - `rules_clean(outputs: dict) -> dict`: score 1 when `outputs["issues"]` has no `error` severity.
    - `sim_ok(outputs: dict) -> dict`: score 1 when `outputs.get("sim_error") is None`.
    - `fault_fixed(outputs: dict, reference_outputs: dict) -> dict`: score 1 when no expected code remains in `outputs["issues"]`.

- [ ] **Step 1: Write the failing tests**

```python
from evals.generators.faults import generate_faults
from evals.templates import TEMPLATES
from circuit_sketcher.circuit.rules import check_rules

ALL = {"LED_NO_RESISTOR","FLOATING_NODE","NO_GROUND","SHORT_SOURCE","OPAMP_INPUT_FLOATING","OVER_RATING_POWER"}

def test_deterministic():
    assert [e.id for e in generate_faults(50, seed=7)] == [e.id for e in generate_faults(50, seed=7)]

def test_fifty_examples_cover_all_codes():
    ex = generate_faults(50, seed=7)
    assert len(ex) == 50 and len({e.id for e in ex}) == 50
    assert ALL <= {c for e in ex for c in e.expected_codes}

def test_rules_detect_every_static_fault():
    for e in generate_faults(50, seed=7):
        if not e.needs_sim:
            assert set(e.expected_codes) <= {i.code for i in check_rules(e.circuit)}, e.id

def test_templates_are_clean():
    for name, c in TEMPLATES.items():
        assert [i for i in check_rules(c) if i.severity == "error"] == [], name
```

`tests/test_code_evaluators.py` checks each evaluator with a hand-built hit and a hand-built miss. Add integration test `test_sim_faults_detected`: for every `needs_sim` example, `check_rules(c, simulate(c, [Op()]).op)` contains its expected code.

- [ ] **Step 2: Run** `uv run pytest tests/test_faults.py tests/test_code_evaluators.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** templates, injectors and evaluators.
- [ ] **Step 4: Run.** Expected: pass, and `-m integration` also passes with the worker up.
- [ ] **Step 5: Implement `evals/push_rule_faults.py`.** It creates or updates LangSmith dataset `rule-faults` with 50 examples: inputs `{"circuit": <json>}`, outputs `{"expected_codes": [...], "components": [...]}`, metadata `{"family", "needs_sim", "fault_id", "seed": 7}`. The first 30 by ID order go into split `dev`. It is idempotent: if the dataset exists with the same `fault_id` set, it does nothing.
- [ ] **Step 6: Implement `evals/run_rules_baseline.py`.** Target `detect(inputs) -> {"issues": [...], "sim_error": str | None}` calls `simulate(c, [Op()])` (catching `SimError` into `sim_error`) and then `check_rules(c, op)`. It runs `langsmith.evaluate(detect, data="rule-faults", evaluators=[detected_expected, sim_ok], experiment_prefix="rules-baseline")`.
- [ ] **Step 7: Run** (needs `LANGSMITH_API_KEY` and the worker) `uv run python -m evals.push_rule_faults` then `uv run python -m evals.run_rules_baseline`. Expected: a LangSmith experiment with `detected_expected` mean 1.0. `sim_ok` mean 1.0 except `short_source` and `lift_ground` examples, which may fail to simulate. Record the actual `sim_ok` per family in `docs/verify/day1.md` along with the experiment URL. If the installed SDK's evaluator signature differs, adapt to its documented signature and note that in the same file.
- [ ] **Step 8: Commit** `git add -A && git commit -m "feat: fault dataset and code evaluators"`

---

### Task 10: Spike A, self-hosted CircuitJS API (throwaway)

**Files:**
- Create: `spikes/circuitjs/index.html` (not part of the app), `docs/spikes/circuitjs-api.md`

- [ ] **Step 1: Get a build.** Follow the circuitjs1 README "Building" section, or use its published web build if one exists. Record which in the spike doc. Downloading needs the user's go-ahead: state the source, file and size first.
- [ ] **Step 2: Serve it on one origin.** Run `python -m http.server` from a folder holding the CircuitJS build and `index.html`.
- [ ] **Step 3: In `index.html`,** set `iframe.contentWindow.oncircuitjsloaded`, then log `exportCircuit()` after drawing an LED across a source. Call `importCircuit(text)` with a hand-written RC circuit, then `getCircuitAsSVG()` via `onsvgrendered`. Hook `onanalyze` and confirm it fires on every edit.
- [ ] **Step 4: Write `docs/spikes/circuitjs-api.md`** with:
  - the exact export text for the LED circuit and for the RC circuit;
  - each element line's field order for R, C, L, V, LED, diode, BJT, op-amp, wire and ground;
  - whether coordinates in the export match the SVG coordinates;
  - whether any API exists to select or colour an element;
  - latency from edit to `onanalyze`;
  - the GPL notice text to ship.
- [ ] **Step 5: Commit** `git add spikes docs/spikes && git commit -m "spike: CircuitJS same-origin API findings"`

Exit: Plan 2 can be written from the spike doc without reopening CircuitJS.

---

### Task 11: Spike B, photo gate measurement

**Files:**
- Create: `src/circuit_sketcher/circuit/spice_import.py`, `src/circuit_sketcher/circuit/match.py`, `evals/photo_gate.py`, `docs/spikes/photo-gate.md`
- Test: `tests/test_spice_import.py`, `tests/test_netlist_match.py`

**Interfaces:**
- Produces:
  - `parse_spice_netlist(text: str) -> Circuit`: reads R, C, L, V, I, D and Q lines with engineering values. Element names become IDs, uppercased and trimmed to the ID regex. Everything else goes into `unsupported`. Ground names `0`, `gnd` and `GND` map to `"0"`, and other node names are lower-cased and sanitized.
  - `netlist_match(pred: Circuit, ref: Circuit, value_rel_tol: float = 0.01) -> bool`: graph isomorphism ignoring node names and component IDs. Matches on kind, pin roles and the main value (`r`, `c`, `l`, `dc`) within `value_rel_tol`.

- [ ] **Step 1: Write the failing tests.**
  - `netlist_match` is true for the LED circuit against a copy with nodes renamed and IDs changed (`R1` to `R7`).
  - It's false when R1 is 4700 instead of 470, and false when the LED is reversed (a and k swapped).
  - `parse_spice_netlist("R1 in out 1k\nC1 out 0 159n\nV1 in 0 AC 1\n.end")` gives 3 components with `c == 159e-9`, and `netlist_match` against `rc_circuit` is true.
- [ ] **Step 2: Run** `uv run pytest tests/test_spice_import.py tests/test_netlist_match.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Use `networkx.algorithms.isomorphism.GraphMatcher` on a bipartite graph: component vertices labelled `kind` and value, node vertices, and edges labelled with pin role. Polarity-free kinds (resistor, capacitor, inductor, switch) give both pins the role `t`.
- [ ] **Step 4: Run.** Expected: pass.
- [ ] **Step 5: Implement `evals/photo_gate.py`** (marker `network`). For up to 50 samples with netlists from the source Task 0 recorded, call Gemini Flash with the image and `Circuit.model_json_schema()` as structured output. Validate the result, compare it to `parse_spice_netlist(ref)` with `netlist_match`, and write per-sample results to `evals/data/photo_gate.jsonl` (gitignored). If CGHD has fewer than 30 samples with netlists, apply design C12: Sketch2Sim if licensed, else hand-label 30.
- [ ] **Step 6: Run it.** Write `docs/spikes/photo-gate.md` with sample count, exact-match rate, the five most common failure types, request count, and the decision: **ship photo path in week 8** if the rate is 80% or more, else **cut** and keep the doc as the README finding.
- [ ] **Step 7: Commit** `git add -A && git commit -m "spike: photo gate measurement"`

---

## Exit criteria for Plan 1 (design week 1)

- `uv run pytest -v` is green. `uv run pytest -m integration -v` is green with the worker running.
- LangSmith shows dataset `rule-faults` (50 examples, `dev` split of 30) and experiment `rules-baseline` with `detected_expected` mean 1.0.
- The worker has no egress and no keys, and builds for arm64.
- `docs/verify/day1.md`, `docs/spikes/circuitjs-api.md` and `docs/spikes/photo-gate.md` are filled in. The photo decision is recorded.
