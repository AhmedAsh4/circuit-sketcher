# deploy/ - VM bootstrap, Caddy, deploy and restore

Single Oracle Free VM setup (`cs-vm`), fail-closed live-run deployment, Caddy clean URLs/maintenance/error pages, nightly Postgres backups, and 8-table restore drill. See [README.md](README.md).

## Files

| File | Purpose |
|---|---|
| `bootstrap.sh` | One-time idempotent VM bootstrap (Postgres 16, Caddy, Docker, uv, systemd, iptables, caddy.env) |
| `deploy.sh` | Local web build + SSH release upload + `# >>> guard` fail-closed `LIVE_RUNS=1` check + smoke |
| `Caddyfile` | HTTPS site config: `(security_headers)` CSP, `@maintenance` 503 handler, clean HTML URLs, JSON/HTML `handle_errors` |
| `backup.sh` | Daily `pg_dump` compressed archive with 14-day retention |
| `restore.sh` | Restore dump into `circuit_restore` and verify 3 checkpoint + 5 auth/quota tables |
| `systemd/` | Unit files for FastAPI (`circuit-sketcher-api.service`) and backups |
