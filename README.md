# Circuit Sketcher

An interactive browser circuit lab built around CircuitJS1: draw schematics, catch electrical rule mistakes and bounded ngspice simulation errors live, inspect deterministic replays, or sign in with GitHub or Google for bounded AI repair proposals.

## How it works

- **Live checks (no sign-in required):** Every schematic edit imports the CircuitJS netlist, checks deterministic wiring/power rules, and runs a bounded ngspice check when the simulator worker is reachable.
- **Replays (no sign-in required):** Starter example circuits include recorded AI repair runs that anyone can step through and verify in ngspice.
- **Live AI fixes (sign-in + daily quota):** Running a live Quick Fix on any circuit requires signing in with GitHub or Google and enforces daily per-user (default 10/day) and global (default 100/day) caps, pausing gracefully when `LIVE_RUNS=0`.

## Running locally

- Python tests (DB-free): `uv run pytest -q`
- Frontend unit tests, lint, build: `npm --prefix web test && npm --prefix web run lint && npm --prefix web run build`
- Simulator worker & Postgres integration: `uv run pytest -m postgres` / `uv run pytest -m integration`
- E2E tests (local scripted API + mock GitHub OAuth): `uv run pytest -m "e2e and not network" -v`

## Site pages & docs

- Bench & static pages: `/` ([web/index.html](web/index.html)), `/about`, `/contact`, `/privacy`, `/terms`, `/cookies`, plus `/404.html`, `/500.html`, and `/maintenance.html`.
- Repo entry map: [AGENTS.md](AGENTS.md) and [CONTEXT.md](CONTEXT.md).
- Deployment & rollout: [deploy/README.md](deploy/README.md).
