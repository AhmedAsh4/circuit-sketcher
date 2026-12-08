# tests - suites by marker

One job: prove each folder's behaviour. Markers in `../pyproject.toml` decide what needs what.

| Command | Runs | Needs |
|---|---|---|
| `uv run pytest -q` | unit tests (default; the markers below are left out) | nothing |
| `uv run pytest -m integration` | `test_sim_integration.py`, fault sims | the sim worker on 127.0.0.1:8001 |
| `uv run pytest -m e2e` | `e2e/`: the CircuitJS build, export loading, the live check, the replay | the CircuitJS build and Playwright; `BASE_URL` points the live check and the replay at a deployed site; the replay skips until `replays/led_no_resistor.json` is recorded |
| `uv run pytest -m corpus` | `corpus/`: every upstream example round trips | `build/cjs-examples/` |
| `uv run pytest -m network` | calls to outside services | API keys in `.env` |

## Fixtures
- `fixtures/circuitjs/`: captured XML and observed pin geometry, from [scripts/](../scripts/CONTEXT.md). Never hand-edited.
- `fixtures/*.raw` and others: ngspice output and netlists used by the parse tests.

## Check
A plan's exit criteria list which of these must pass; all of them pass before a merge.
