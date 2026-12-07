# sim-worker - sandboxed ngspice

One job: run allow-listed netlists through ngspice and return raw results. Never a shell.

## Map
- `server.py`: the HTTP worker on port 8001.
- `validate.py`: byte-identical copy of `../src/circuit_sketcher/sim/validate.py`; change both or neither.
- `Dockerfile`, `requirements.txt`: the image.
- Sandbox settings live in `../docker-compose.yml`: read-only root, tmpfs, no capabilities, CPU, memory and pid limits, loopback-only port, no masquerade, dead DNS. `../docker-compose.dev.yml` adds a host network for local tests only.

## Inputs
- Reference: the sandbox rulings in [docs/rulings.md](../docs/rulings.md) (search "hostlink", "dns").
- Run locally: `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build sim-worker`.

## Check
Run `uv run pytest -m integration` with the worker up. A sandbox change also needs the egress check on the VM (see [deploy/](../deploy/CONTEXT.md)).
