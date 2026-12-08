"""Checkpoint durability on a real Postgres. Set DATABASE_URL to a throwaway database to run these."""
import os
import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from circuit_sketcher.api import store as store_module
from circuit_sketcher.graph import checkpoint as checkpoint_module
from circuit_sketcher.graph.checkpoint import main, open_checkpointer, open_pool, setup_checkpointer

DATABASE_URL = os.environ.get("DATABASE_URL", "")


def test_empty_url_gives_in_memory_saver():
    with open_checkpointer("") as saver:
        assert isinstance(saver, InMemorySaver)
    with open_checkpointer(None) as saver:
        assert isinstance(saver, InMemorySaver)


@pytest.mark.postgres
@pytest.mark.skipif(not DATABASE_URL, reason="DATABASE_URL is not set")
def test_setup_idempotent():
    setup_checkpointer(DATABASE_URL)
    setup_checkpointer(DATABASE_URL)


@pytest.mark.postgres
@pytest.mark.skipif(not DATABASE_URL, reason="DATABASE_URL is not set")
def test_restart_resumes(make_lab, fixture_text):
    setup_checkpointer(DATABASE_URL)
    cfg = {"configurable": {"thread_id": uuid.uuid4().hex}}
    with open_checkpointer(DATABASE_URL) as saver:
        first = make_lab(checkpointer=saver).invoke(
            {"circuitjs": fixture_text("circuitjs/led_no_resistor.xml"), "request": "fix"}, cfg)
        assert first["__interrupt__"][0].value["proposal"]["ops"]
    with open_checkpointer(DATABASE_URL) as saver:
        out = make_lab(checkpointer=saver).invoke(Command(resume={"type": "approve"}), cfg)
    assert out["outcome"] == "Fixed and checked by simulation."


def test_main_rejects_unknown_argument(capsys):
    assert main(["bogus"]) != 0
    assert "usage" in capsys.readouterr().err.lower()


def test_main_requires_database_url(monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert main(["setup"]) != 0
    assert "DATABASE_URL" in capsys.readouterr().err


def test_open_pool_passes_pool_bounds(monkeypatch):
    seen = {}

    class FakePool:
        def __init__(self, url, **kwargs):
            seen["url"] = url
            seen["kwargs"] = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(checkpoint_module, "ConnectionPool", FakePool)
    with open_pool("postgresql://u:p@127.0.0.1:5432/db") as pool:
        assert isinstance(pool, FakePool)
    assert seen["url"] == "postgresql://u:p@127.0.0.1:5432/db"
    assert seen["kwargs"]["min_size"] == 2
    assert seen["kwargs"]["max_size"] == 6
    assert seen["kwargs"]["open"] is True


def test_store_cli_rejects_bad_args_and_missing_database_url(monkeypatch, capsys):
    assert store_module.main(["bogus"]) == 2
    assert "usage" in capsys.readouterr().err.lower()
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert store_module.main(["setup"]) == 1
    assert "DATABASE_URL" in capsys.readouterr().err
