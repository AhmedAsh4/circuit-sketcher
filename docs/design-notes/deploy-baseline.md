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
