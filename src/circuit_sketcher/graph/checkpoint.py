"""Checkpointer factory: in-memory when no database is configured, Postgres otherwise.

Run `python -m circuit_sketcher.graph.checkpoint setup` once (deploy does) to create the tables.
"""
import contextlib
import os
import sys
from collections.abc import Iterator

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from circuit_sketcher.graph.graph import lab_serde

_USAGE = "usage: python -m circuit_sketcher.graph.checkpoint setup"


@contextlib.contextmanager
def open_pool(database_url: str) -> Iterator[ConnectionPool]:
    """Yield an open Postgres pool shared by the checkpointer and auth store."""
    with ConnectionPool(
        database_url,
        min_size=2,
        max_size=6,
        kwargs={"autocommit": True, "row_factory": dict_row},
        open=True,
    ) as pool:
        yield pool


@contextlib.contextmanager
def open_checkpointer(database_url: str | None) -> Iterator[BaseCheckpointSaver]:
    """Yield a checkpointer; the Postgres pool is closed on exit."""
    if not database_url:
        yield InMemorySaver(serde=lab_serde())
        return
    with open_pool(database_url) as pool:
        yield PostgresSaver(pool, serde=lab_serde())


def setup_checkpointer(database_url: str) -> None:
    """Create the checkpoint tables. Safe to run any number of times."""
    with open_checkpointer(database_url) as saver:
        saver.setup()


def main(argv: list[str]) -> int:
    if argv != ["setup"]:
        print(_USAGE, file=sys.stderr)
        return 2
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        print("DATABASE_URL is not set; cannot set up the checkpointer.", file=sys.stderr)
        return 1
    setup_checkpointer(url)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
