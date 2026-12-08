# Deploy (v0 check, plus Postgres, backups and replays; native services)

A public HTTPS page where anyone can draw and see the live check, and watch a recorded fix. Caddy,
the API and Postgres 16 run as native systemd services; only the sim-worker runs in a container.
Code reaches the VM with `git archive` over SSH. Nothing is pushed to GitHub.

## Owner steps (once)

1. Create an Oracle Always Free VM with Ubuntu 24.04. v0 runs on a VM.Standard.E2.1.Micro
   (1 GB of memory), since Ampere A1 capacity was sold out in the home region. An A1 VM
   (2 OCPU / 12 GB, also free) is the target once capacity allows. Never pick a paid shape.
2. In the VCN security list, open ingress TCP 80 and 443. Keep SSH limited to your own IP.
   Never open 5432: Postgres listens on localhost only.
3. Register a DuckDNS subdomain and point it at the VM's public IP.
4. Add the VM to `~/.ssh/config` as host `cs-vm`, then check that `ssh cs-vm true` works.
5. On the VM, create `/etc/circuit-sketcher/env` (it holds no secrets yet):

   ```
   SITE_HOST=<name>.duckdns.org
   SIM_WORKER_URL=http://127.0.0.1:8001
   ```

   Append to this file, never replace it after the bootstrap: the bootstrap adds `DATABASE_URL`
   once. The bootstrap also sets its owner and mode (`root:circuit`, 0640).
6. Backups need no setup: they go to the VM's own disk (see Backup and restore drill below).
7. Model and tracing keys (owner step 3). Append to `/etc/circuit-sketcher/env`:

   ```
   GEMINI_API_KEY=<key>
   GROQ_API_KEY=<key>
   LANGSMITH_API_KEY=<key>
   LANGSMITH_TRACING=true
   QUICKFIX_MODEL=<model name>
   FALLBACK_MODEL=<model name>
   ```

   Leave `LIVE_RUNS` unset. The deploy's smoke check fails if `/api/config` is not
   `{"live_runs":false}`; Plan 4 turns it on.

## Env keys

| File | Key | Who writes it |
|---|---|---|
| `/etc/circuit-sketcher/env` | `SITE_HOST`, `SIM_WORKER_URL` | owner |
| | `DATABASE_URL` | `bootstrap.sh`, once, with a generated password |
| | `GEMINI_API_KEY`, `GROQ_API_KEY`, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `QUICKFIX_MODEL`, `FALLBACK_MODEL` | owner |
| | `LIVE_RUNS` | nobody until Plan 4 |
| `/etc/circuit-sketcher/caddy.env` (0644, root) | `SITE_HOST`, copied from `env` | `bootstrap.sh` |

## Bootstrap (once; safe to repeat)

```
ssh cs-vm 'sudo bash -s' < deploy/bootstrap.sh
```

It adds 2 GB of swap and installs Caddy, Docker with compose, Postgres 16, uv, Python 3.12 and git;
creates the `circuit` service user and `/srv/circuit-sketcher/{releases,web}`; opens 80 and 443
in the VM's own iptables rules; and copies `SITE_HOST` (only that key) from the env file to
`/etc/circuit-sketcher/caddy.env`, which a `caddy.service` drop-in loads, so Caddy never holds
`DATABASE_URL` or the model keys. For Postgres it writes a small
config (`listen_addresses = 'localhost'`, 64 MB of shared buffers, 20 connections), creates the
role and database `circuit` and, only when the env file has no `DATABASE_URL`, generates a
password and writes the URL. It never prints either. A second run changes nothing.

Re-run it after changing `SITE_HOST`; it restarts Caddy when `caddy.env` or the drop-in changed.
A VM bootstrapped before 2026-12-07 loaded the whole env file into Caddy: re-run the bootstrap
once, which rewrites the drop-in and restarts Caddy so the secrets leave its environment.

## Deploy and rollback

```
deploy/deploy.sh HEAD
deploy/deploy.sh <previous-ref>   # rollback
```

Each deploy builds the web app and CircuitJS on your PC (a 1 GB VM runs out of memory
building them), so your PC needs Node, npm and uv. It then builds into `/srv/circuit-sketcher/releases/<short-sha>/`
(this includes `replays/`, which `git archive` ships with the ref), runs
`python -m circuit_sketcher.graph.checkpoint setup` against Postgres, moves the `current`
symlink, copies the web build to `/srv/circuit-sketcher/web/` and restarts the API. If the
database setup fails, the deploy stops before anything is switched. If the smoke check fails
(health, a static rule issue, a sim answer, or `/api/config` not `{"live_runs":false}`) it points
`current` back at the previous release and exits non-zero. The last 3 releases are kept.

The Caddyfile, the units and `backup.sh` / `restore.sh` come from the checkout you deploy from,
not from the ref, so a rollback to a ref older than `deploy/` still runs. Such a ref also brings
its own `docker-compose.yml`; one from before this task does not publish the worker port, so the
check runs without the sim until the next deploy.

## Backup and restore drill

`circuit-sketcher-backup.timer` runs `circuit-sketcher-backup.service` every night at 03:30 UTC
(`Persistent=true`, so a missed run happens at the next boot). The script dumps the `circuit`
database (`pg_dump -Fc | gzip`) into `/var/lib/circuit-sketcher-backups/` (mode 0700, owner
`postgres`, created by systemd) as `circuit-<UTC timestamp>.dump.gz`, writing a `.partial` file
first so a failed dump leaves nothing behind, and deletes dumps older than 14 days. The service
runs as the `postgres` user. Backups share the VM's disk: they cover a bad deploy or a dropped
table, not a lost VM (ruling 2026-12-08: no paid Object Storage).

Run it by hand, and read the result:

```
ssh cs-vm 'sudo systemctl start circuit-sketcher-backup.service; sudo journalctl -u circuit-sketcher-backup.service -n 5 --no-pager'
```

Drill: restore the newest dump into a scratch database and compare its checkpoint row counts
with the live database:

```
sudo /usr/local/lib/circuit-sketcher/restore.sh "$(sudo sh -c 'ls -1 /var/lib/circuit-sketcher-backups/circuit-*.dump.gz | tail -n1')" circuit_restore
for t in checkpoints checkpoint_blobs checkpoint_writes; do echo "$t live: $(sudo runuser -u postgres -- psql -X -q -t -A -d circuit -c "SELECT count(*) FROM $t")"; done
sudo runuser -u postgres -- dropdb circuit_restore
```

The drill passes only if `restore.sh` exits 0, none of the three tables is `missing`,
`checkpoints` has more than 0 rows (once any run has been recorded), and each restored count is
close to the live count (rows written after the dump explain a gap). The exit code alone is not
enough.

`restore.sh <file> [database]` creates the database if it is missing and restores into it plainly;
into a database that already exists it runs `pg_restore --clean --if-exists`. It exits non-zero if
a checkpoint table is missing after the restore. It defaults to `circuit_restore` and refuses `circuit` unless
`RESTORE_INTO_LIVE=yes` is set. Record the drill time in `docs/design-notes/deploy-baseline.md`.

## Content Security Policy

The CSP is enforcing (header `Content-Security-Policy` in the Caddyfile). It was built from a
scan of the CircuitJS bundle and the web app, not from recorded violations (Plan 2 recorded
none): `style-src` allows `'unsafe-inline'` because CircuitJS creates `<style>` elements, images,
media and workers allow `blob:`, and `connect-src 'self'` covers the run and replay streams. No
`'unsafe-eval'`. Violations seen in the browser console on the live site:

- (none recorded yet; Plan 3 Task 10 Step 4 checks the replay test)
