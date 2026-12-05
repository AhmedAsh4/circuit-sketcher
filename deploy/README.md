# Deploy (v0: check only, native services)

A public HTTPS page where anyone can draw and see the live check. Caddy and the API run as
native systemd services; only the sim-worker runs in a container. Code reaches the VM with
`git archive` over SSH. Nothing is pushed to GitHub.

## Owner steps (once)

1. Create an Oracle Always Free VM with Ubuntu 24.04. v0 runs on a VM.Standard.E2.1.Micro
   (1 GB of memory), since Ampere A1 capacity was sold out in the home region. An A1 VM
   (2 OCPU / 12 GB, also free) is the target once capacity allows. Never pick a paid shape.
2. In the VCN security list, open ingress TCP 80 and 443. Keep SSH limited to your own IP.
3. Register a DuckDNS subdomain and point it at the VM's public IP.
4. Add the VM to `~/.ssh/config` as host `cs-vm`, then check that `ssh cs-vm true` works.
5. On the VM, create `/etc/circuit-sketcher/env` (it holds no secrets yet):

   ```
   SITE_HOST=<name>.duckdns.org
   SIM_WORKER_URL=http://127.0.0.1:8001
   ```

   The file needs mode 0640 and owner `root:circuit`. The `circuit` user exists only after
   the bootstrap, so set the owner after it: `sudo chown root:circuit /etc/circuit-sketcher/env`.

## Bootstrap (once; safe to repeat)

```
ssh cs-vm 'sudo bash -s' < deploy/bootstrap.sh
```

It adds 2 GB of swap and installs Caddy, Docker with compose, uv, Python 3.12 and git; creates the
`circuit` service user and `/srv/circuit-sketcher/{releases,web}`; opens 80 and 443 in the
VM's own iptables rules; and points Caddy at the env file.

## Deploy and rollback

```
deploy/deploy.sh HEAD
deploy/deploy.sh <previous-ref>   # rollback
```

Each deploy builds the web app and CircuitJS on your PC (a 1 GB VM runs out of memory
building them), so your PC needs Node, npm and uv. It then builds into `/srv/circuit-sketcher/releases/<short-sha>/`, moves the `current`
symlink, copies the web build to `/srv/circuit-sketcher/web/` and restarts the API. If the
smoke check fails it points `current` back at the previous release and exits non-zero. The
last 3 releases are kept.

The Caddyfile and the API unit come from the checkout you deploy from, not from the ref, so
a rollback to a ref older than `deploy/` still runs. Such a ref also brings its own
`docker-compose.yml`; one from before this task does not publish the worker port, so the
check runs without the sim until the next deploy.

## Content Security Policy

The CSP is report-only. Violations seen in the browser console on the live site:

- (none recorded yet)
