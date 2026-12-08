# circuit_sketcher - core library and HTTP API

One job: turn a drawn circuit into issues a learner can act on, and serve that over HTTP.

## Map
- `circuit/`: the schema (`schema.py`), units, part specs, the rule checks (`rules.py`), the sim measurements against part limits (`measure.py`), netlists for ngspice (`netlist.py`), edits, netlist matching, SPICE import.
- `circuitjs/`: CircuitJS XML in (`xml_import.py`, the trust boundary for user input) and out (`xml_export.py`); pin geometry observed from the running app (`geometry.py`).
- `sim/`: the worker client, result parsing, and `validate.py`, the netlist allow list. `../../sim-worker/validate.py` must stay a byte-identical copy.
- `feedback.py`: online feedback (fault_fixed, rules_clean, verified) on a run's LangSmith root run; off unless `LANGSMITH_TRACING` is set.
- `graph/`: the lab graph; `langgraph.json` at the repo root points Studio at its `dev_graph` factory.
- `check.py`: one check: import, static rules, then a bounded operating-point sim.
- `api/app.py`: `POST /api/check` (issues and measurements), `POST /api/preview` (a proposal's ops applied to a posted circuit, exported as XML) and `GET /api/health`, with body caps and a per-client rate limit.
- `api/replays.py`: `GET /api/replays/{gallery_id}`, a recorded real run from `replays/` streamed as SSE; anonymous, no `LIVE_RUNS`.

## Inputs
- Reference: `../../tests/fixtures/circuitjs/` (captured XML) and [docs/rulings.md](../../docs/rulings.md).
- Run locally: `uv run uvicorn circuit_sketcher.api.app:app --port 8000`; the sim needs the worker on `SIM_WORKER_URL` (see `../../.env.example`).

Do NOT load: `../../web/public/circuitjs/` (built CircuitJS), `../../build/`.

## Check
Run `uv run pytest -q`; when `check.py`, `sim/` or `netlist.py` changed, also `uv run pytest -m integration` with the worker up.
