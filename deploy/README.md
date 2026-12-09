# Deploy (Postgres, native services, auth, quotas and static pages)

A public HTTPS page where anyone can draw, see live schematic checks, and watch recorded runs, while
signed-in users run bounded live AI fixes. Caddy, the API and Postgres 16 run as native systemd
services; only `sim-worker` runs in a container. Code reaches the VM with `git archive` over SSH.
Nothing is pushed to GitHub.

## Owner steps (once)

1. Create an Oracle Always Free VM with Ubuntu 24.04. The deployment runs on a `VM.Standard.E2.1.Micro`
   (1 GB of memory) until Ampere A1 capacity is available in the home region. Never pick a paid shape.
2. In the VCN security list, open ingress TCP 80 and 443. Keep SSH limited to your own IP.
   Never open 5432: Postgres listens on localhost only.
3. Register a DuckDNS subdomain and point it at the VM's public IP.
4. Add the VM to `~/.ssh/config` as host `cs-vm`, then check that `ssh cs-vm true` works.
5. On the VM, create `/etc/circuit-sketcher/env` (append only after bootstrap adds `DATABASE_URL`):

   ```
   SITE_HOST=circuit-sketcher.duckdns.org
   SIM_WORKER_URL=http://127.0.0.1:8001
   ```

6. Create OAuth apps (for Step B below):
   - **GitHub OAuth App:** homepage `https://circuit-sketcher.duckdns.org`, callback URL
     `https://circuit-sketcher.duckdns.org/api/auth/callback/github`.
   - **Google OAuth 2.0 Web Client:** consent screen links `/privacy` and `/terms`, authorized
     redirect URI `https://circuit-sketcher.duckdns.org/api/auth/callback/google`.

## Env keys

| File | Key | Who writes it |
|---|---|---|
| `/etc/circuit-sketcher/env` | `SITE_HOST`, `SIM_WORKER_URL` | owner |
| | `DATABASE_URL` | `bootstrap.sh`, once, with a generated password |
| | `GEMINI_API_KEY`, `GROQ_API_KEY`, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `QUICKFIX_MODEL`, `FALLBACK_MODEL` | owner |
| | `PUBLIC_ORIGIN`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | owner (Step B) |
| | `USER_DAILY_RUNS` (10), `GLOBAL_DAILY_RUNS` (100), `LIVE_RUNS` (1 or 0) | owner |
| `/etc/circuit-sketcher/caddy.env` (0644, root) | `SITE_HOST`, copied from `env` | `bootstrap.sh` |

## Bootstrap (once; safe to repeat)

```
ssh cs-vm 'sudo bash -s' < deploy/bootstrap.sh
```

Adds 2 GB of swap, installs Caddy, Docker with compose, Postgres 16, uv, Python 3.12 and git,
creates `/srv/circuit-sketcher/{releases,web}`, opens 80 and 443, configures Postgres on localhost,
writes `DATABASE_URL` once, and copies `SITE_HOST` into `/etc/circuit-sketcher/caddy.env`.

## Two-step rollout (Plan 4) and rollback

```
# Step A: with LIVE_RUNS unset/0 on the VM, ship auth tables, pages and Caddy config first.
deploy/deploy.sh HEAD

# Owner adds PUBLIC_ORIGIN, OAuth client IDs/secrets, model keys and LIVE_RUNS=1 to /etc/circuit-sketcher/env.

# Step B: re-run deploy (or verify smoke with live_runs=true and 401 on anonymous threads).
deploy/deploy.sh HEAD

# Rollback (only permitted when LIVE_RUNS is not 1 if target predates auth store.py)
deploy/deploy.sh <previous-ref>
```

Each deploy builds the web app and CircuitJS locally, uploads the release to `/srv/circuit-sketcher/releases/<short-sha>/`,
runs `circuit_sketcher.graph.checkpoint setup` and (when `store.py` exists) `circuit_sketcher.api.store setup`,
enforces the fail-closed live-run guard before build/activation and during smoke rollback (`LIVE_RUNS=1`
refuses any release without `src/circuit_sketcher/api/store.py`, and smoke failure stops `circuit-sketcher-api`
instead of rolling back to a pre-auth release), switches `current` and `/srv/circuit-sketcher/web/`, and
runs smoke checks (`/api/health`, `/api/config`, `/api/auth/me`, anonymous `POST /api/threads`,
`/api/check`, `/privacy`, and `/does-not-exist` 404).

Optionally export `VITE_GITHUB_ISSUES_URL` before deploying so `/contact` includes a GitHub Issues link.

## Kill switch and maintenance mode

- **Kill switch (pause live AI runs, keep replays and static checks online):**
  Set `LIVE_RUNS=0` in `/etc/circuit-sketcher/env` and run `sudo systemctl restart circuit-sketcher-api`.
- **Maintenance mode (503 `maintenance.html` on pages and 503 JSON on `/api/*`; `/api/health` and static assets remain reachable):**
  ```
  sudo touch /srv/circuit-sketcher/maintenance.on
  # finish maintenance work, then restore traffic:
  sudo rm -f /srv/circuit-sketcher/maintenance.on
  ```

## Backup and restore drill (8 tables)

`circuit-sketcher-backup.timer` runs nightly at 03:30 UTC, keeping compressed `pg_dump` files in
`/var/lib/circuit-sketcher-backups/` for 14 days.

Drill:

```
sudo /usr/local/lib/circuit-sketcher/restore.sh "$(sudo sh -c 'ls -1 /var/lib/circuit-sketcher-backups/circuit-*.dump.gz | tail -n1')" circuit_restore
for t in checkpoints checkpoint_blobs checkpoint_writes users oauth_states sessions threads daily_runs; do echo "$t live: $(sudo runuser -u postgres -- psql -X -q -t -A -d circuit -c "SELECT count(*) FROM $t")"; done
sudo runuser -u postgres -- dropdb circuit_restore
```

`restore.sh` reports counts for all 8 tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`,
`users`, `oauth_states`, `sessions`, `threads`, `daily_runs`). The 3 checkpoint tables are always required;
pre-Plan 4 dumps with zero auth tables still restore, while a partial auth schema fails.

## Content Security Policy

Enforcing CSP in `deploy/Caddyfile` (`(security_headers)`), applied to normal responses, error pages,
and maintenance responses: `script-src 'self'`, `style-src 'self' 'unsafe-inline'` (CircuitJS dynamic styles),
`img-src 'self' data: blob:`, `media-src 'self' data: blob:`, `worker-src 'self' blob:`, `connect-src 'self'`,
`object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `frame-ancestors 'self'`.
