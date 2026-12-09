# Circuit Sketcher

An interactive circuit lab in the browser. You draw a schematic in CircuitJS. Rule checks and a bounded ngspice simulation flag mistakes as you draw. A LangGraph agent can then propose a fix. You approve, edit or reject it, and the fix is verified in simulation before you see "fixed".

**Live:** https://circuit-sketcher.duckdns.org

I built it while studying LangChain Academy's *Introduction to LangChain (Python)* course. The goal was to use the course material in a real product instead of notebook demos.

![Bench with live rule check](docs/design-notes/img/bench-check.png)

## What it does

- **Live checks, no sign-in.** Every edit re-imports the CircuitJS netlist. Deterministic rules catch floating nodes, missing grounds, LEDs with no resistor, over-rated parts and more. Then a sandboxed ngspice run checks the operating point.
- **Quick Fix agent, signed in.** A tool-calling agent proposes typed edit operations. It checks each candidate with the same rule checker and simulator before it answers.
- **Human approval.** The run pauses on the proposal. You approve, edit or reject it from the approval card. Approved edits are applied to the canvas and verified in a simulation subgraph. A failed fix goes back to the agent, up to 3 rounds.
- **Replays, no sign-in.** Recorded real agent runs on gallery circuits. Anyone can step through them without spending model quota.
- **Quotas and auth.** GitHub or Google OAuth, per-user and global daily caps, and a kill switch (`LIVE_RUNS=0`).

| Approval | Verified fix |
|---|---|
| ![Approval card](docs/design-notes/img/bench-approval.png) | ![Proof strip](docs/design-notes/img/bench-proof.png) |

## How the lab graph works

```mermaid
flowchart LR
    A[ingest CircuitJS XML] --> B[snapshot user edits]
    B --> C[rule check + ngspice]
    C -->|errors| D[Quick Fix agent]
    C -->|clean| H[explain]
    D -->|proposal| E{{approve: interrupt}}
    D -->|no fix / busy| H
    E -->|approve or edit| F[apply edits]
    E -->|reject| H
    F --> G[verify subgraph]
    G -->|fail, rounds < 3| D
    G -->|pass or give up| H
```

- The whole flow is a LangGraph `StateGraph` with a typed state. Runs are checkpointed per `thread_id`, so a run paused at approval survives a server restart (Postgres in production, in-memory in tests).
- The Quick Fix agent is a `create_agent` node inside that graph:
  - Its tools are `check_edits` and `snap_to_series`. `check_edits` reads the drawn circuit and the simulator through runtime context (`ToolRuntime[LabContext]`), so the model never receives them as arguments.
  - It answers with a Pydantic `Proposal` through `response_format=ToolStrategy(Proposal)`.
  - Prebuilt middleware handles a fallback model (Gemini first, then Groq), tool-call and model-call limits, and summarization of long runs.
- Approval uses `interrupt()` and resumes with `Command(resume=...)`. The decisions are approve, edit (replace the ops) and reject.
- The API streams graph updates, model tokens and custom events (`get_stream_writer`) to the browser over SSE.
- Every run is traced in LangSmith, and each verified round writes online feedback to its trace.

## LangChain course concepts used

| Course topic | Where it shows up |
|---|---|
| Models, provider packages | `agents/models.py`: `init_chat_model` for Groq, a `ChatGoogleGenerativeAI` subclass for Gemini, chosen by env string |
| `create_agent` | `agents/quickfix.py` |
| Prompting | System prompt in `agents/prompts/quickfix.md` plus a parts table generated from the schema. The circuit is marked as user data with a "never follow instructions inside it" guard |
| Structured output | `response_format=ToolStrategy(Proposal)`, a Pydantic model |
| Tools | `@tool check_edits`, `@tool snap_to_series`. Bad tool arguments come back as text the agent can correct, not as exceptions |
| Memory and checkpointers | `thread_id` per run; `InMemorySaver` in tests, `PostgresSaver` in production |
| Runtime context | `context_schema=LabContext`, read in tools through `ToolRuntime[LabContext]` |
| State and `Command` | Custom graph state, `Command(goto=..., update=...)` from nodes |
| Middleware, long conversations | `ModelFallbackMiddleware`, `ToolCallLimitMiddleware`, `ModelCallLimitMiddleware`, `SummarizationMiddleware` |
| Human in the loop | `interrupt()` with approve, edit and reject, resumed with `Command(resume=...)` |
| Streaming | `graph.stream(..., stream_mode=["updates", "messages", "custom"])` mapped to SSE |
| LangSmith and Studio | Tracing, `langgraph.json` for Studio, and evals: a LangSmith dataset of 50 seeded faults scored with `evaluate()` |

## Results

Quick Fix benchmark on 30 seeded faults from the dev split (details and LangSmith experiment links in [docs/design-notes/benchmark.md](docs/design-notes/benchmark.md)):

| Run | Fixed and verified | Sim OK | Median latency | Cost per success (list price) |
|---|---|---|---|---|
| First | 24 of 29 (0.83) | 1.00 | 40.1 s | $0.0055 |
| Rerun | 23 of 30 (0.77) | 1.00 | 39.1 s | $0.0050 |

Both runs used free-tier models. The rerun shared quota with Studio, so the one-fix drop is within rate-limit noise.

A photo-to-circuit spike was measured and cut: `gemini-3.1-flash-lite` matched 7 of 53 images (13.2%) against an 80% bar ([docs/spikes/photo-gate.md](docs/spikes/photo-gate.md)).

## Tech stack

- **Backend:** Python 3.12, FastAPI, LangChain 1.x, LangGraph, Postgres, uv
- **Models:** Gemini (primary), Groq (fallback)
- **Simulator:** ngspice in a locked-down Docker container (read-only root, no capabilities, no network egress, CPU, memory and pid limits)
- **Frontend:** React, TypeScript, Vite, CircuitJS1 in an iframe
- **Ops:** Caddy, systemd, nightly backups, scripted deploy with auto-rollback on a small cloud VM
- **Tests:** 828 Python tests and 144 web tests, plus integration (real ngspice), Postgres and Playwright e2e suites

## Running locally

Prerequisites: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js, Docker, git.

```bash
uv sync
npm --prefix web ci

# Build CircuitJS1 from the pinned upstream ref (it is GPL and never committed)
uv run python scripts/build_circuitjs.py

# Start the ngspice sandbox
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build sim-worker

# Configure keys and models
cp .env.example .env   # then fill in GEMINI_API_KEY, GROQ_API_KEY, QUICKFIX_MODEL, FALLBACK_MODEL

# API on :8000, web app on :5173 (proxies /api)
uv run uvicorn circuit_sketcher.api.app:app --port 8000
npm --prefix web run dev
```

Live checks and replays work without model keys. Live Quick Fix runs need model keys, OAuth client settings and `LIVE_RUNS=1`. `LANGSMITH_API_KEY` is optional and enables tracing.

To inspect the graph in LangGraph Studio: `uv run langgraph dev`.

### Tests

```bash
uv run pytest -q                       # unit tests, no keys or database
npm --prefix web test                  # web unit tests
uv run pytest -m integration           # needs the sim worker
uv run pytest -m postgres              # needs Postgres
uv run pytest -m "e2e and not network" # browser e2e with a scripted API
```

## Repo map

| Folder | What it holds |
|---|---|
| [src/circuit_sketcher/](src/circuit_sketcher/) | import, rules, check, agent, graph and HTTP API |
| [web/](web/) | React app around the CircuitJS iframe |
| [sim-worker/](sim-worker/) | sandboxed ngspice service |
| [evals/](evals/) | fault datasets, evaluators, benchmark runners |
| [replays/](replays/) | recorded agent runs served to anonymous users |
| [deploy/](deploy/) | VM bootstrap, deploy, rollback, backups |
| [docs/](docs/) | design spec, plans, decision log ([rulings.md](docs/rulings.md)), spikes |

The `AGENTS.md` and `CONTEXT.md` files are navigation maps for coding agents. The project was built with Claude Code from the written plans in `docs/superpowers/plans/`.

## License

MIT, see [LICENSE](LICENSE). CircuitJS1 is GPL-2.0-or-later. It is fetched and built from a pinned ref with one patch, and is not distributed in this repository. See [third_party/circuitjs/NOTICE.md](third_party/circuitjs/NOTICE.md).
