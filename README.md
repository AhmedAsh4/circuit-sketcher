# Circuit Sketcher

An interactive circuit lab for learners and makers. Draw a circuit, see rule problems pointed out by code, and let an agent propose fixes that you approve and that a simulation proves.

Work in progress.

## Local Postgres (optional)

Checkpoints live in memory unless `DATABASE_URL` is set. To test restart durability against a throwaway database:

```
docker run --rm -d -p 127.0.0.1:5433:5432 -e POSTGRES_PASSWORD=dev --name cs-pg postgres:16
DATABASE_URL=postgresql://postgres:dev@127.0.0.1:5433/postgres uv run pytest -m postgres -v
docker stop cs-pg
```

Create the tables once with `python -m circuit_sketcher.graph.checkpoint setup` (deploy runs it). The VM uses a native Postgres, not Docker.
