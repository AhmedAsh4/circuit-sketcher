# Circuit Sketcher: design

Date: 2026-12-01. Status: draft for approval.
Facts marked "verified" were checked against docs.langchain.com and langchain.com/pricing on 2026-12-01.

## 1. Intent

One flagship portfolio project for GitHub, CV and LinkedIn that proves agent engineering skill, not domain specialism. It must:

1. Have a public demo a stranger can try in about 2 minutes.
2. Exercise every LCAE exam topic (Build, Test, Deploy, Monitor) and the LangGraph course material through features the app actually needs.
3. Not be generic (no PDF chat, generic RAG, support bot, research assistant) and not Arabic/document AI or legal/finance/procurement work.
4. Cost close to $0 to build and host.

The vehicle is an interactive circuit lab for learners and makers. The user draws a circuit (or describes it, or later photographs it). Code points at what is wrong. An agent proposes fixes the user approves, and every fix is proven by simulation.

Positioning: Flux Copilot (paid PCB tool) already does natural-language circuit design and AI review. This project is open source, every fix is simulation-proven, it targets learners and makers, and it publishes its own benchmark. Academic prior art to cite: Sketch2Sim, Masala-CHAI / Auto-SPICE, the LLM+SPICE power-supply study (15% to 91% with simulator feedback, 269 tasks), NetlistBench. Verify every arXiv ID before citing.

## 2. Goals, non-goals, anti-goals

Goals
- Draw in CircuitJS, see rule problems highlighted live, ask the agent to fix or to meet a spec, approve each change, see it re-simulated.
- One benchmark with three agent architectures, published results, production routing decided by the results.
- Every LCAE topic and LangGraph course concept mapped to a real feature (section 11).

Non-goals
- A custom schematic editor. CircuitJS is the editor.
- Building a perception model. The photo path is a thin wrapper over a vision model or it is cut.
- Live multi-region serving. Explained in a README design note only.
- Any paid LangSmith plan. Deployment revisions and Insights are explained, not demoed (decision Q7).

Anti-goals (failure even if it works)
- The model writes raw SPICE netlists, or gets a generic shell.
- A fix is shown as working without a simulation result behind it.
- A stranger has to sign in before seeing anything useful.
- One abuser can drain the free model quota for everyone.
- Agents that exist for the architecture diagram, not because an LLM is the right tool.

## 3. Constraints and verified facts

- LangSmith Developer plan: $0, 1 seat, 5k base traces/month, then pay as you go. Base traces kept 14 days, extended traces 180 days. Agent Server: N/A on Developer. (verified)
- Plus: $39/seat/month, 10k traces, 1 small serverless Agent Server included. Insights is Plus/Enterprise only and needs a workspace model (falls back to OpenAI, which needs an OpenAI key). (verified) Not used, per Q7.
- Self-hosted standalone Agent Server needs `LANGGRAPH_CLOUD_LICENSE_KEY`, Postgres, Redis and egress to beacon.langchain.com. (verified) So the public backend is open-source LangGraph in our own FastAPI.
- Double texting is an Agent Server feature, not in open-source LangGraph. (verified) We implement our own per-thread policy.
- deepagents: AGENTS.md memory, SKILL.md skills, todo planning, subagents, automatic summarization and offloading of large tool results to its filesystem, backends `StateBackend` / `StoreBackend` / `FilesystemBackend` / `CompositeBackend`. Sandbox backends add a generic shell `execute` tool. (verified) We do not use a sandbox backend, see 7.4.
- create_agent prebuilt middleware includes `ModelFallbackMiddleware`, `ToolCallLimitMiddleware`, model call limits, human-in-the-loop, summarization, PII. No prebuilt per-user rate limit or spend cap found; those are custom middleware. (verified)
- LangSmith regions: no migration between regions; one org cannot have workspaces in different regions. (verified) Basis for the multi-region README note.
- CircuitJS JS API (`exportCircuit`, `importCircuit`, `getCircuitAsSVG`, `onanalyze`, `onupdate`) only works when the iframe is same-origin with the page. Loads circuits via `?cct=` / `?ctz=` URL params. GPL-2.0. (verified from repo) No per-element highlight API found.
- Hosting: Oracle Always Free VM (assume ARM64 Ampere; all images must be arm64), Caddy. Frontend, CircuitJS and API served from the VM on one origin under a free DuckDNS hostname (Q8). v1 runs the API, Postgres and Caddy as native systemd services, with only the sim-worker in a container; v2 moves every service into Docker Compose (Q9).
- Models: Gemini free tier (prompts used for training, quota per project), Groq free tier, local RX 9070 for offline evals.

## 4. Decisions (locked in conversation)

| # | Decision | Chosen | Alternatives considered |
|---|---|---|---|
| Q1 | Backend | Open-source LangGraph + FastAPI + Postgres on Oracle VM. Graph kept `langgraph.json`-compatible; assistants and Agent Server double texting recorded under `langgraph dev`. | Plus managed backend ($39+/mo, demo dies when unpaid); hybrid (two code paths). |
| Q2 | Editor | CircuitJS as the real editor, synced both ways (export and import). Reason: the user draws and the app highlights issues. | One-way export with side-panel editing (cheaper by 2 to 3 weeks); custom React Flow canvas. |
| Q3 | Agents | Supervisor with 2 real workers: Designer (Send fan-out over 3 strategies) and Verifier (different provider, adversarial). Simulation-analyst subagent inside deepagents. Parts becomes a tool, Tutor becomes the "Beginner tutor" assistant config. | Keep 4 agents (2 fake); 2 workers without fan-out. |
| Q4 | Photo path | Last phase, capped at 1 week. Ship only if Gemini Flash reaches 80% or more exact netlist match on the CGHD subset with netlists; otherwise cut and publish the number. Upload notice names Gemini free tier. | Cut now; move it first. |
| Q5 | Architectures | One benchmark, three arms: (1) create_agent Quick Fix, (2) deepagents Design Lab, (3) supervisor team reusing arm 2 as its Designer. Router sends each problem type to the arm that wins on pass rate per dollar. | Team always for spec tasks; user picks mode. |
| Q6 | Anonymous access | Anonymous users draw and get live rule checks. Agent "Fix it" on gallery circuits plays back a recorded real run, labeled as a replay. Live agent runs need GitHub or Google sign-in, with a daily per-user quota. | Anonymous live runs limited by IP; sign-in for everything. |
| Q8 | Hosting origin | Everything served by Caddy on the VM under one free DuckDNS hostname: React build, self-hosted CircuitJS, `/api`. Same origin, so SameSite=Lax cookies work, no CORS, Let's Encrypt TLS, $0. | Paid domain (~$10/yr); Cloudflare Pages with `/api` proxy (needs a domain, more moving parts). |
| Q7 | Paid month | None. LCAE 3.1 (deployment, revision) and 4.4 (Insights) covered by README explanation and `langgraph dev` screenshots. | One Plus month in week 9; decide in week 8. |
| Q9 | Releases | Two public releases, each with its own LinkedIn post. **v1.0** (end of week 9, after the LCAE and LangGraph courses): the full agent app; API, Postgres and Caddy as native systemd services; only the sim-worker is a container, because it is the sandbox. **v2.0** (after the owner's Docker course): the whole stack in Docker Compose, planned then so it applies what the course teaches. All configuration comes from environment variables from day one, so v2 is a packaging change, not a code change. v1 records baseline deploy numbers for v2's before and after. | Everything in Compose in v1 (v2 has no story); no containers in v1 (removes the sandbox from a public demo). |

My calls (correct any of these):
- C1. Converter, rules and netlist builder live in Python only. The browser sends raw CircuitJS text; the backend returns JSON, issues and coordinates. One source of truth, tested with pytest.
- C2. Frontend: Vite + TypeScript + React, small. CircuitJS iframe, side panel, streaming log. Built to static files and served by Caddy (Q8).
- C3. Verifier on Groq; Designer, Quick Fix and text-to-circuit on Gemini; local model as an eval arm only.
- C4. Circuit tools (`check`, `simulate`, `snap_to_series`) are also exposed as an MCP server and loaded by the agents through `langchain-mcp-adapters`. Covers the "Tools with MCP" course lesson with a real feature (makers can use the tools from their own assistant). About 2 days. Strike it if unwanted.
- C5. Highlighting uses a "Check" snapshot: `getCircuitAsSVG()` plus our own markers at parsed element coordinates, and an issue list beside the canvas. No overlay on the live iframe.
- C6. Double-text policy in the public app: reject (HTTP 409 with "a run is in progress") by default, enqueue as an option. Interrupt/rollback only under `langgraph dev`.
- C7. Repo licensed MIT; CircuitJS served unmodified from its own path with its GPL license and source link in NOTICE. Confirm the GPL reading before launch.
- C8. Sandbox reached over an internal Docker network with no internet egress, not by mounting the Docker socket.
- C9. Thread state is the source of truth; the canvas is a view. At the start of every run the canvas is imported; if it differs from the thread's circuit, a `user` EditRecord holding a full snapshot is appended first, so hand edits made before a run survive undo and fork. Hand edits after the last run are unsaved canvas state, like an unsaved document. The canvas is read-only while a run is in progress. Our importer assigns IDs; matching parts across exports (for showing a diff) uses kind plus position and is display-only, never relied on for correctness.
- C10. Router rule: an arm is eligible for a problem type only if its pass rate is within 5 points of the best arm's; among eligible arms, lowest list-price-equivalent cost per success wins. Arm 3 is live only behind the "Expert designer" assistant, limited to 2 runs per user per day or unlimited with BYOK. If the free quota returns 429 after fallback, the run fails with a clear message and the user's quota is not charged.
- C11. Specs from text: the model extracts structured targets, then a `confirm_spec` interrupt shows them as an editable form before any design work. The user corrects values and resumes (this is also the "edit a value and resume" HITL case). Extraction accuracy is scored on `describe-tasks`. The demo flow uses a gallery circuit with a prefilled spec so a stranger only clicks confirm.
- C12. Photo gate data fallback: if CGHD has fewer than 30 samples with netlists, use Sketch2Sim if its license allows; otherwise hand-label 30 CGHD images (about 1 day). If neither is possible by day 5, cut the photo path then.

## 5. Architecture

```
Browser ── https://<name>.duckdns.org (one origin)
     ▼
Caddy (Let's Encrypt TLS) on Oracle VM
  /            React build (static)
  /circuitjs/  unmodified CircuitJS build (same origin as the React app)
  /api/*       reverse proxy to FastAPI
     │  page: onanalyze -> debounce 500 ms -> exportCircuit() -> POST /api/check
     ▼
FastAPI  ── /check (no LLM, anonymous OK)
         ── /runs (auth, quota, thread lock) -> LangGraph graph
         ── /replays/{gallery_id} (anonymous, stored events)
         ── /auth/* (GitHub, Google OAuth)
     │            │                     │
     ▼            ▼                     ▼
 Postgres     sim-worker container   LangSmith (traces, datasets,
 (checkpointer, (ngspice, internal     experiments, feedback)
  store, users,  network only,
  threads, quotas, no secrets,
  replays)       CPU/mem/time limits)
     ▲
 MCP server (same tools: check, simulate, snap_to_series)
```

Process layout by release (Q9)
- v1: Caddy, FastAPI (uvicorn under systemd, run by uv) and Postgres are native services on the VM. The sim-worker is the Plan 1 container on its internal network; FastAPI reaches it through the one published loopback port. Deploy is `deploy/deploy.sh <ref>`: it sends the code to the VM with `git archive` over SSH into a new release folder, runs `uv sync`, the web build and migrations, switches the `current` symlink and restarts the units. Rollback is redeploying the previous ref; the last 3 releases are kept.
- v2: every box above is a Compose service. Only Caddy publishes ports. Postgres data sits in a named volume. Images are built in CI for arm64 and pulled by digest; rollback is the previous image tag.

Request flows
- Anonymous check: CircuitJS text, then `import`, then rule checks, then response with issues and coordinates. No model call, no trace (or sampled).
- Replay: stored stream events of a real recorded run, re-emitted with original timing compressed. Labeled "Replay of a real run".
- Live run: auth, quota check, spend cap check, thread lock, graph run with streaming (`updates`, `messages`, `custom`), interrupts for approval, re-simulation of every applied edit, feedback written to the trace.

## 6. Internal circuit format

Rules
- Units are SI floats in `params`. Engineering strings ("4k7", "159n") are accepted only at boundaries (UI, model output) and normalized by `units.parse()`.
- Nets are implicit: each pin names a node. Node `"0"` is ground.
- IDs match `^[A-Z]{1,3}[0-9]{1,3}$`; node names match `^[a-z0-9_]{1,24}$`. Everything else is rejected, which makes SPICE injection impossible by construction.
- `layout` is optional. It is present when the circuit came from CircuitJS and is used for round trips and highlight coordinates.
- `drawing` holds the wire and ground boxes kept from the import, so an export reproduces the drawn wires. Like `layout`, it is never shown to the model.

Example (LED driver with a spec):

```json
{
  "schema_version": 1,
  "title": "LED driver",
  "components": [
    {"id": "V1", "kind": "vsource", "pins": {"p": "vcc", "n": "0"},
     "params": {"dc": 9.0}},
    {"id": "R1", "kind": "resistor", "pins": {"a": "vcc", "b": "n1"},
     "params": {"r": 470.0}, "tolerance": 0.05, "rating": {"power_w": 0.25}},
    {"id": "D1", "kind": "led", "pins": {"a": "n1", "k": "0"},
     "params": {"vf": 2.0, "if_max": 0.02, "color": "red"}}
  ],
  "layout": {
    "R1": {"x1": 240, "y1": 160, "x2": 336, "y2": 160}
  },
  "spec": {
    "targets": [
      {"kind": "current", "component": "D1", "target": 0.015, "tol": 0.1},
      {"kind": "power_margin", "component": "R1", "min_ratio": 2.0}
    ]
  }
}
```

Component kinds in v1: `resistor`, `capacitor`, `inductor`, `vsource` (dc, ac, sine, pulse), `isource`, `diode`, `led`, `npn`, `pnp`, `opamp`, `timer555`, `switch`. Anything else imported from CircuitJS is kept in an `unsupported` list and the UI shows "not checked".

Spec target kinds in v1: `dc_voltage` (node), `current` (component), `ac_cutoff` (in, out, -3 dB frequency), `gain_db` (in, out, frequency), `frequency` (node, oscillation), `duty_cycle`, `power_margin` (component rating vs dissipated). Each target maps to one ngspice analysis and one measurement in code.

Issue format (output of rule checks):

```json
{"code": "LED_NO_RESISTOR", "severity": "error",
 "components": ["D1"], "nodes": ["vcc"],
 "message": "D1 is driven straight from V1 with no current-limiting resistor.",
 "coords": [{"x": 400, "y": 160}]}
```

Rule codes in v1: `FLOATING_NODE`, `SHORT_SOURCE`, `NO_GROUND`, `LED_NO_RESISTOR`, `OVER_RATING_POWER`, `OVER_RATING_CURRENT`, `OVER_RATING_VOLTAGE`, `OPAMP_INPUT_FLOATING`, `UNSUPPORTED_PART`.

Edits: the agent never rewrites the whole circuit. It proposes typed operations, which makes approval per change, minimality scoring and the append-only history straightforward:

```json
[{"op": "add_component", "component": {"id": "R2", "kind": "resistor",
   "pins": {"a": "vcc", "b": "n1"}, "params": {"r": 470.0}}},
 {"op": "reconnect_pin", "component": "D1", "pin": "a", "node": "n1"},
 {"op": "set_param", "component": "R1", "param": "r", "value": 470.0},
 {"op": "remove_component", "component": "R9"}]
```

Each applied batch becomes an `EditRecord {id, ops, author (agent arm or user), reason, sim_id, accepted, ts}`.

## 7. Graph layout

### 7.1 Schemas (multiple schemas lesson)

- Input schema: `{input_kind: "circuitjs" | "text" | "photo", circuitjs_text?, text?, image_ref?, spec?, request: "fix" | "design" | "explain"}`
- Output schema: `{circuit, issues, edits, sim_summaries, explanation}`
- Internal state:

```python
class LabState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    circuit: Circuit                                       # replaced only by apply_edits
    edits: Annotated[list[EditRecord], operator.add]       # append-only history
    issues: list[Issue]                                    # overwritten by check
    sims: Annotated[dict[str, SimSummary], merge_dicts]    # summaries only; raw output in files
    spec: Spec | None
    candidates: Annotated[list[Candidate], operator.add]   # Send fan-out results
    verdict: Verdict | None
    rounds: int
```

### 7.2 Top-level graph

```
START
  └─ ingest ──(conditional: input_kind)──┬─ import_circuitjs   (code)
                                         ├─ text_to_circuit    (structured output)
                                         └─ photo_subgraph     (vision + interrupt: confirm unclear parts)
  └─ snapshot_user_edits (code: C9)
  └─ check            (code: rules + baseline sim via verify_subgraph)
  └─ confirm_spec     (interrupt, only when a spec was extracted from text: C11)
  └─ route            (conditional: router config from benchmark)
        ├─ nothing to do ─────────────────────────────► explain
        ├─ rule issues  ─► arm chosen for rule faults
        └─ spec target  ─► arm chosen for spec tasks
  arm (1, 2 or 3) proposes edit ops
  └─ approve          (interrupt: approve / reject / edit a value and resume)
  └─ apply_edits      (code, appends EditRecord)
  └─ verify_subgraph  (sim + rules + spec scoring)
        ├─ pass ─► explain (dynamic prompt by skill level) ─► END
        └─ fail and rounds < max ─► back to the same arm with the failure summary
```

- Arm 1 (`create_agent`): tools `check`, `simulate`, `snap_to_series`, `propose_edits`. Middleware: model fallback (Gemini to Groq on 429), tool call limit, model call limit, custom quota and spend cap, summarization.
- Arm 2 (`deepagents`): same tools plus todo planning, AGENTS.md, SKILL.md per circuit family, simulation-analyst subagent with an isolated context that reads full sim output from the agent filesystem and returns a short summary.
- Arm 3 (team): supervisor node routing with `Command(goto=...)`:
  - `designer_fanout`: `Send` three times with strategies (minimal change, textbook topology, parts-bin first). Each runs arm 2 as a subgraph on a copy of the circuit. Results land in `candidates` and are scored by `verify_subgraph`.
  - `pick_best`: code picks the highest-scoring candidate.
  - `verifier` (Groq): attacks the winner with worst-case tolerance and Monte Carlo runs through the `simulate` tool, plus thermal checks. It returns a counterexample or approval.
  - The supervisor either sends the counterexample back to the Designer (bounded rounds) or passes the candidate to `approve`.
- Shared subgraphs: `photo_subgraph`, `verify_subgraph`.

### 7.3 Persistence, memory, streaming, concurrency

- Checkpointer: `PostgresSaver` in prod, `InMemorySaver` in tests. A restart test demonstrates durability (LCAE 3.5).
- Thread = one user's circuit session. Run = each request. Metadata on every run: `thread_id`, hashed `user_id`, assistant, arm, model.
- Time travel: undo forks from the checkpoint before the last `apply_edits`; "try another design" forks from any earlier checkpoint. The UI shows the edit history as a tree from `get_state_history`.
- Store namespaces: `("users", user_id, "profile")` holds skill level (profile schema); `("users", user_id, "parts_bin")` holds parts (collection schema). `user_id` comes from our auth via run config, not Agent Server auth.
- Streaming: `updates` for node progress, `messages` for tokens, `custom` for `sim_progress`, `canvas_update` (new CircuitJS text) and `issues`.
- Double texting: Postgres advisory lock per thread. Policy C6.

### 7.4 Sandbox

- `sim-worker` container: ngspice plus a small HTTP handler that accepts only a netlist built by our code. Internal Docker network with no egress, no secrets in env, read-only root, tmpfs work dir, CPU and memory limits, 10 s wall clock per sim.
- Netlists never contain `.control` blocks; the builder only emits analysis cards. The worker also rejects any `.control`, `.include`, `.lib` or shell escape as a second line of defense.
- No deepagents sandbox backend: it would hand the model a shell, which breaks the anti-goal.
- Open item: op-amp and 555 SPICE models. Use behavioral subcircuits we write ourselves or models with a clear license.

## 8. Evaluation

Datasets (LangSmith)
- `rule-faults`: clean templates per family with injected faults and exact labels (fault code, component). 50 in week 1, 150 by week 5.
- `spec-tasks`: 60 tasks across filters, dividers, LED drivers, op-amps, 555 timers with measurable targets.
- `describe-tasks`: text prompts with a reference circuit and spec (seed from CircuitFormer if its license allows).
- `photo-gate`: CGHD samples that have netlists (license permitting).
- `regressions`: rejected fixes and failed specs from live traffic, added automatically (LCAE 2.5).

Code evaluators: `sim_ok`, `rules_clean`, `spec_met` (within tolerance), `fault_fixed` (labeled fault code gone), `edit_ops` (count versus reference), `cost_usd_equiv`, `latency_s`.
LLM-as-judge: `explanation_clarity` (relative to skill level), `fix_minimality`. Aligned against hand labels from an annotation queue (LCAE 2.4).

Experiments
- E1: three arms on `rule-faults` and `spec-tasks` (pass rate, cost, latency). Decides the router.
- E2: models (Gemini Flash, Groq, local on RX 9070) on the winning arm.
- E3: skills on versus off for arm 2.

Online
- Every live applied edit is re-simulated in the graph, so code feedback (`spec_met`, `rules_clean`) is attached to every live trace through the SDK. Works on any plan.
- The judge scores a 10% sample. If online evaluators are not on the Developer plan, a nightly job runs the judge and writes feedback through the SDK.

Trace budget: 5k base traces per month. `/check` is not traced. Experiments use a 30-example dev split; full runs only for E1 to E3 milestones. Check the overage price before the first full run.

## 9. Deploy, security, abuse

- Auth: GitHub and Google OAuth in FastAPI; HttpOnly SameSite=Lax session cookie; CSRF token on state-changing routes.
- Authorization: `threads.owner_id`; every thread route checks the owner. Shared links are signed read-only tokens. Admin role from an env allowlist gates eval dashboards.
- Secrets: server-side `.env` only. Never in the web build or the sim worker. BYOK keys sent per request in a header, used in memory, never stored or logged (inputs masked in traces).
- Quotas: per-user daily runs (start at 10), per-user daily token spend cap (custom middleware), global daily spend cap, global kill switch env flag. Anonymous users get `/check` with an IP rate limit and replays.
- Uploads (photo phase): 5 MB cap, EXIF stripped, image moderation, auto-delete after 24 h, notice that photos go to Gemini free tier. Text returned by the vision model is treated as data; a middleware strips instruction-like text before it reaches the Designer.
- Backups: nightly `pg_dump` to the VM's free object storage. The same script works in v1 and v2; only the connection string changes.
- Service hardening in v1: each systemd unit runs as its own non-root user with `NoNewPrivileges`, `ProtectSystem=strict` and a private `/tmp`. Postgres listens on loopback only. v2 replaces this with container users, read-only roots and per-service networks.
- Multi-region: README design note only, based on the verified region facts in section 3.

## 10. Monitoring

- Traces read for failed design loops; runs grouped into threads by `thread_id` metadata (LCAE 4.1, 4.2).
- Cost per run, per user and per successful design (list-price equivalent, since free tiers cost $0). Sentiment from approve/reject, undo clicks and thumbs as feedback keys (LCAE 4.3).
- Online evals versus Insights: online code and judge feedback live; Insights explained in the README with what it would add (LCAE 4.4, per Q7).
- Alerts on fix success (feedback score), cost, simulator errors, latency. If alerts are not on Developer, a cron script queries the LangSmith API and posts to a webhook (LCAE 4.5).

## 11. Syllabus coverage

| Item | Feature |
|---|---|
| 1.1 create_agent vs deepagents | Arms 1 and 2, experiment E1 |
| 1.2 Middleware | Fallback, tool and model call limits, HITL, summarization, custom quota and spend cap, photo text filter |
| 1.3 Context engineering | Sim output offloaded to files with summaries, todo planning, analyst subagent |
| 1.4 AGENTS.md, SKILL.md | House rules; one skill per circuit family; E3 |
| 1.5 Sandboxing | sim-worker (7.4) |
| 2.1 Code vs judge | Section 8 evaluators |
| 2.2 Online vs offline | Datasets plus live re-sim feedback |
| 2.3 Experiments | E1 to E3, published |
| 2.4 Evaluator alignment | Annotation queue plus judge alignment |
| 2.5 Adding examples | `regressions` dataset from live rejections |
| 3.1 Terminology | Graph, assistants, threads, runs live; deployment and revision via README (Q7) |
| 3.2 Multi-region | README design note |
| 3.3 Secrets | Section 9 |
| 3.4 Authn vs authz | OAuth vs owner checks, read-only links, admin role |
| 3.5 Storage durability | Postgres vs in-memory, restart test |
| 4.1 to 4.5 | Section 10 |
| Course 1: create_agent, models, streaming, tools, memory, HITL | Arm 1, streaming modes, checkpointer, approve interrupt |
| Course 1: Tools with MCP | MCP server (C4) |
| Course 1: Structured output | Text and photo to circuit JSON |
| Course 1: Dynamic prompt | Skill-level explanation via Store profile |
| Course 2: Deep Agents | Arm 2 |
| Courses 3, 5: LangSmith reliability, monitoring | Sections 8, 10 |
| Courses 4, 6: Managed agents, Agent Server | `langgraph dev` recording; README (Q7) |
| LangGraph M1: router, Studio | Ingest and route edges; Studio in demo video |
| LangGraph M2: schemas, reducers, trim, summarization, external memory | 7.1, summarization middleware, Postgres |
| LangGraph M3: streaming, breakpoints, edit state, time travel | 7.3, approve interrupt with value edit |
| LangGraph M4: parallelization, subgraphs, map-reduce | Send fan-out, shared subgraphs |
| LangGraph M5: Store, profile, collection | Skill level, parts bin |
| LangGraph M6: deployment, double texting, assistants | Own lock (C6); `langgraph dev` for assistants and built-in double texting |

## 12. Repo structure

```
circuit-sketcher/
  README.md  LICENSE (MIT)  NOTICE (CircuitJS GPL, models)
  AGENTS.md                 # agent house rules (always simulate before claiming success)
  langgraph.json  pyproject.toml (uv)  docker-compose.yml (v1: sim-worker only)  .env.example
  deploy/       Caddyfile  systemd/*.service  deploy.sh  backup.sh   (v1; v2 adds Dockerfiles and grows docker-compose.yml)
  src/circuit_sketcher/
    circuit/    schema.py units.py rules.py netlist.py edits.py specs.py
    circuitjs/  export.py import_.py layout.py
    sim/        client.py parse.py montecarlo.py
    tools/      check.py simulate.py snap.py mcp_server.py
    agents/     quickfix.py designlab.py team.py prompts/
    graph/      state.py graph.py router.py subgraphs/{photo.py, verify.py}
    middleware/ quota.py spend_cap.py photo_text_filter.py
    api/        app.py auth.py routes.py locks.py replays.py
    store.py
  skills/       filters/ dividers/ led-drivers/ opamps/ timer555/   (one SKILL.md each)
  sim-worker/   Dockerfile server.py models/
  web/          Vite React app; public/circuitjs/ (unmodified build + LICENSE)
  evals/        generators/{faults.py, specs.py} datasets/ evaluators/{code.py, judge.py}
                run_experiment.py photo_gate.py
  tests/        test_units.py test_rules.py test_netlist.py test_roundtrip.py ...
  docs/         design-notes/ (multi-region, benchmark results) superpowers/specs/
```

## 13. Phased plan

Demo live at the end of week 3. Evals from week 1. Each week ends with its exit check.

| Week | Build | Exit check |
|---|---|---|
| 1 | Circuit schema, units, rules, netlist builder, sim-worker, fault generator, LangSmith `rule-faults` (50) with code evaluators. Spikes: self-hosted CircuitJS API, CGHD photo gate, free-plan feature check. | `pytest` green; 50 faulty circuits detected by rules with exact labels; sim-worker runs an RC filter from JSON; photo gate number recorded |
| 2 | CircuitJS export and import, round-trip tests on CircuitJS example circuits, `/check`, highlight snapshot UI, public check-only deploy on the VM as native services (Q9) | Round trip passes on all supported example circuits; drawing an LED without a resistor shows a marker within 1 s, locally and on the public URL |
| 3 | Arm 1 with middleware and approval interrupt, StateGraph and reducers, Postgres checkpointer, streaming, replays, Postgres and backups added to the week-2 deploy | Public URL: anonymous draw, check and replay work; E1 arm 1 baseline on `rule-faults` |
| 3b | Fix layout (kept wires, neighbour placement, orthogonal routes), 5 harder gallery circuits with replays, bench UI (Blueprint whiteprint), proof of each fix | A fixed gallery circuit has no diagonal wire and its new part sits beside its neighbours; the proof shows ngspice values before and after |
| 4 | OAuth, authorization, quotas, spend caps, kill switch, live runs, undo and fork, Store, thread lock, MCP server | Signed-in user fixes own circuit live; undo works; second request during a run gets 409 |
| 5 | Arm 2 deepagents, `simulate` tool with offloading, AGENTS.md, skills, analyst subagent, `spec-tasks` (60) | Arm 2 scored on both datasets; E3 run |
| 6 | Arm 3 supervisor, Send fan-out, Verifier with Monte Carlo; full E1; router follows the winner | Published E1 table; router config committed |
| 7 | Online feedback, sampled judge, annotation queue and alignment, alerts (or cron fallback), cost per successful design, regressions dataset, E2 with local model | Alignment score recorded; an alert fires in a forced test |
| 8 | Photo path cut by the week-1 gate (7 of 53, 13.2%, see `docs/spikes/photo-gate.md`). Write up the gate result; the rest of the week is buffer | Gate write-up committed |
| 9 | Buffer, README, design notes, `langgraph dev` recording (assistants, double texting, Studio), demo video. Record v1 deploy baseline (steps, deploy time, rollback time, fresh-VM setup time) in `docs/design-notes/deploy-baseline.md`. Tag `v1.0`, post 1 | A stranger completes the 2-minute flow unaided; baseline numbers committed |

After v1.0 (not scheduled by week):
- **v2.0, container release**, planned after the owner's Docker course so the plan uses its material. Scope: Compose for every service; multi-stage arm64 builds; non-root users, read-only roots, healthchecks; a named Postgres volume; per-trust-zone networks; images built, scanned and pushed to GHCR in CI and pulled by digest; one-command deploy and rollback by image tag. Exit check: the same e2e suite passes against the Compose stack, and `docs/design-notes/deploy-baseline.md` gains the v2 column. Tag `v2.0`, post 2 with the before and after.
- **v3, optional**, only if the owner takes a Kubernetes course: the v2 images on k3s on the same VM (the free A1 shape allows 4 cores and 24 GB). Not planned until then.

## 14. Week 1, day by day

- Day 1: Create repo. Sign in to LangSmith free plan and record which of these exist: online evaluators, alerts, annotation queues, evaluator alignment. Check Gemini and Groq free-tier quotas and data terms. Open the CGHD, Sketch2Sim, CircuitFormer and Masala-CHAI license pages and record each license.
- Day 2: `schema.py`, `units.py` with tests; `netlist.py` for R, C, L, sources, diode, LED.
- Day 3: `sim-worker` container (arm64), RC low-pass end to end: JSON to netlist to ngspice to measured cutoff.
- Day 4: `rules.py` for the nine rule codes; `faults.py` generator; push 50 examples to LangSmith with `rules_clean` and `fault_fixed` evaluators.
- Day 5: Spike A: self-host CircuitJS, call `exportCircuit`, `importCircuit`, `getCircuitAsSVG` and `onanalyze` from a page on the same origin. Spike B: run Gemini Flash on 50 CGHD photos with netlists and score exact netlist match. Write both results down.

## 15. Verify first (before relying on them)

1. Free-plan availability of online evaluators, alerts, evaluator alignment (day 1, in the UI).
2. Dataset licenses: CGHD (CC BY 3.0 vs CC BY-SA 3.0), Sketch2Sim, CircuitFormer, Masala-CHAI.
3. arXiv IDs and numbers for every README citation.
4. CircuitJS same-origin API on a self-hosted build, and the GPL reading for C7.
5. Licenses for op-amp and 555 SPICE models.
6. Whether `langgraph dev` supports assistants and all four double-texting strategies locally.
7. LangSmith trace overage price.
8. Gemini free-tier quota for the chosen model, and Groq vision model availability.
9. ngspice and all images available for arm64.

## 16. Risks

| Risk | Mitigation |
|---|---|
| CircuitJS import edge cases eat the schedule | Supported-part list, `unsupported` banner, round-trip tests on the example corpus from day 1 |
| Auto-layout of agent-added parts looks bad in CircuitJS | Kept wires plus neighbour placement and orthogonal routes (plan 3b); round-trip nets test on every export |
| Free quota drained | No model calls for anonymous users, per-user and global caps, kill switch |
| Trace budget drained by experiments | Dev split of 30, untraced `/check`, full runs only at milestones |
| Narrow audience | The CV story is the agent engineering and benchmark, not circuits |
| Team loses the benchmark | Publish it; the router uses the winner |
| Gemini free tier changes | Fallback middleware to Groq, BYOK path |
| v1 native deploy becomes rework in v2 | Config only through environment variables; deploy steps kept in one script; the rework is the point of post 2 |

## 17. Left to the builder

- Exact prompts, skill contents, and the three Designer strategies' wording.
- CircuitJS layout heuristics for agent-added parts and text-generated circuits.
- Monte Carlo sample counts and tolerance distributions.
- UI styling and component structure.
- Exact quota numbers after the first week of traffic.
