# tests/ - pytest suites and fixtures

Unit, Postgres integration, deployment guard, brand asset, and Playwright end-to-end tests.

| Path | What it holds |
|---|---|
| `conftest.py`, `fakes.py`, `auth_helpers.py` | Shared fixtures (`make_lab`), scripted chat models (`ScriptedChatModel`, `proposal_message`), auth cookie/CSRF test helpers |
| `fixtures/`, `corpus/` | CircuitJS XML test schematics and fault corpus cases |
| `test_auth_store.py`, `test_auth_config.py`, `test_auth_routes.py`, `test_api_quota.py` | DB-free auth store, OAuth/PKCE/CSRF/session, quota and lease unit tests |
| `test_api_runs.py`, `test_api_check.py`, `test_replays.py`, `test_feedback.py` | HTTP check/preview/run/replay/feedback API tests |
| `test_store_postgres.py`, `test_checkpoint.py` | `@pytest.mark.postgres` integration tests against Postgres 16 (5 auth/quota tables + 20-thread concurrency race + lease contention) |
| `test_deploy_guard.py`, `test_brand_assets.py` | Shell fail-closed guard/Caddy/restore tests via bash and PNG/ICO header checks |
| `test_sim_integration.py`, `test_quickfix_live.py`, `test_live_env.py` | Containerized ngspice worker integration and live-key smoke tests |
| `test_*.py` | Schema, rules, edits, netlist, placement, routing, layout metrics, CircuitJS XML unit tests |
| `e2e/appserver.py`, `e2e/mock_oauth.py`, `e2e/scripted_api.py` | E2E runner (`vite preview` + uvicorn/scripted API + local stdlib mock GitHub OAuth) and error/export helpers |
| `e2e/test_auth_flow.py`, `e2e/test_public_pages.py`, `e2e/test_live_check.py`, `e2e/test_replay.py`, `e2e/test_live_run.py`, `e2e/test_circuitjs_build.py`, `e2e/test_export_loads.py` | Playwright browser suites (`e2e`, and `network` for `test_live_run.py`) |
