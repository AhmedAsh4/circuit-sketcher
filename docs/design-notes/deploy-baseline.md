# Deploy baseline

One column per deploy style. Week 9 adds v1; v2 adds its own.

| | v0 (check only, native) |
|---|---|
| Steps the owner runs by hand | 5: create the VM with the `cs-vm` key, open TCP 80 and 443 in the security list, register the DuckDNS name, write `/etc/circuit-sketcher/env`, run `bootstrap.sh` |
| Fresh-VM setup time | 2 min 29 s for `bootstrap.sh` (second run 19 s, no changes), then 1 min 46 s for the first deploy (61 s of it the sim-worker image build) |
| Deploy time | 38 to 44 s from the PC (16 to 19 s of it on the VM), image cached |
| Rollback time | 43 s (`deploy.sh ef66e1b`, 18 s on the VM) |
| Idle RAM (API, Caddy, sim-worker) | API 56 MB, Caddy 29 MB, sim-worker 46 MB; 370 of 952 MB used on the VM, with dockerd 66 MB and containerd 30 MB |

Measured 2026-12-06 on a VM.Standard.E2.1.Micro (1/8 OCPU, 1 GB, Ubuntu 24.04, 2 GB swap). Exposure: a TCP connect scan of ports 1 to 10000 found only 22, 80 and 443 open; 8000 and 8001 do not answer.

Plan 3 deploy, 2026-12-08, same VM, with Postgres 16 and backups on the VM disk:

- Bootstrap rerun (adds Postgres): exit 0; second run changes nothing.
- Deploy `593d918`: 67 s from the PC, 48 s on the VM; smoke check 13 s, `/api/config` is `{"live_runs":false}`.
- Idle RAM: 451 of 952 MB used, Postgres 41 MB of it.
- Backup and restore drill: one checkpoint row written with the app's Postgres saver (no model keys on the VM yet), `circuit-sketcher-backup.service` run by hand (1594 bytes), restored into `circuit_restore` with `restore.sh`, counts equal to live (checkpoints 1, blobs 0, writes 0), scratch database dropped: 2 s for restore, compare and drop. The drill row was deleted afterwards.
- Exposure: TCP connect scan of ports 1 to 10000 found only 22, 80 and 443; 5432, 8000 and 8001 do not answer. No CSP violations in the browser during the public replay.
