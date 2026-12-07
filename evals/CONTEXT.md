# evals - datasets, evaluators and model gates

One job: measure the rules and models against circuits we break on purpose. Not part of the deployed app.

## Map
- `templates.py`: clean template circuits; also used by tests and the gallery script.
- `generators/faults.py`: breaks templates into labelled faults.
- `evaluators/code.py`: code evaluators (detected, fixed, rules clean, sim ok, edit ops).
- `run_quickfix.py`, `prices.py`: the E1 arm 1 runner (Quick Fix over the dev split) and the list prices for its cost column; results go in [docs/design-notes/benchmark.md](../docs/design-notes/benchmark.md).
- `push_rule_faults.py`, `run_rules_baseline.py`: the LangSmith dataset and baseline.
- `photo_gate.py`, `colab/`: the photo-path gate (cut; see [docs/spikes/photo-gate.md](../docs/spikes/photo-gate.md)).
- `env.py`: loads `../.env` quietly; keys are named in `../.env.example`.
- `data/`: run output, git-ignored.

## Inputs
- Needs the `evals` extra (`pyproject.toml`) and, for LangSmith or Gemini runs, API keys in `.env`.

Do NOT load: `data/`.

## Check
Run `uv run pytest -q` for the offline parts; runs that call a service are marked `network` and need keys.
