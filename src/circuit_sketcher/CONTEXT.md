# src/circuit_sketcher/ - core library and HTTP API

Deterministic circuit representation, CircuitJS import/export, electrical rules, bounded ngspice checks, LangGraph Quick Fix workflow, and authenticated FastAPI routes.

| Path | What it holds |
|---|---|
| `circuit/` | Schema, netlist ops, deterministic edits (`edits.py`), layout (`place.py`, `route.py`) |
| `circuitjs/` | XML import/export (`xml_import.py`, `xml_export.py`) for CircuitJS schematics |
| `sim/` | Bounded ngspice client (`client.py`) and output parser |
| `check.py` | Rule + simulation check pipeline (`run_check`, `check_circuit`) |
| `agents/` | LLM model wiring (`primary_model`, `fallback_model`) and Quick Fix tool agent |
| `tools/` | Agent tools (`check_edits`, `snap_to_series`) |
| `graph/` | LangGraph repair state machine (`graph.py`, `state.py`) and Postgres checkpointer pool (`checkpoint.py`) |
| `feedback.py` | User run feedback recording |
| `api/app.py` | FastAPI HTTP app, lifespan, `/api/health`, `/api/check`, `/api/preview` |
| `api/store.py` | Auth/session/thread/lease/daily quota `AuthStore` (`InMemoryAuthStore`, `PostgresAuthStore`, CLI `setup`) |
| `api/auth.py` | GitHub & Google OAuth 2.0 (PKCE S256) routes, `/api/config`, `/api/auth/me`, `/api/auth/logout` |
| `api/session.py` | Opaque `cs_session` / `cs_oauth` cookies, CSRF and `Origin` checks, env limit parsing, `live_runs` |
| `api/limits.py` | Token-bucket `RateLimiter` for checks and OAuth endpoints |
| `api/runs.py` | Authenticated SSE live runs, resume, feedback, active-run lease & atomic daily quota enforcement |
| `api/replays.py` | Public deterministic replay loader and SSE route |
| `api/sse.py` | SSE formatting helpers |
