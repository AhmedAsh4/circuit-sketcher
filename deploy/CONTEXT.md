# deploy - the VM and how releases reach it

One job: put a git ref live on the VM, and take it back if it fails. The owner's steps and commands are in [README.md](README.md); this file only routes.

## Map
- `bootstrap.sh`: one-time VM setup; safe to run again.
- `deploy.sh <ref>`: builds web and CircuitJS on the PC, uploads, starts the worker, swaps the release, runs the smoke check, and rolls back on its own if the check fails. Rollback is the same command with an earlier ref.
- `Caddyfile`, `systemd/`: installed by `deploy.sh` on every deploy.
- Measured numbers: [docs/design-notes/deploy-baseline.md](../docs/design-notes/deploy-baseline.md).

## Inputs
- Outside the repo: the SSH host alias cs-vm in the owner's SSH config, and the env file /etc/circuit-sketcher/env on the VM (`SITE_HOST`, `SIM_WORKER_URL`).

Do NOT load: `.superpowers/deploy/` logs unless debugging a deploy.

## Check
`deploy.sh` exits 0 only when the smoke check passed (health, a static rule issue, and a sim answer). Then run `BASE_URL=https://circuit-sketcher.duckdns.org uv run pytest -m e2e tests/e2e/test_live_check.py`.
