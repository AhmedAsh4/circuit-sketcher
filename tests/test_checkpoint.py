"""Checkpoint durability on a real Postgres. Set DATABASE_URL to a throwaway database to run these."""
import os
import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from circuit_sketcher.graph.checkpoint import main, open_checkpointer, setup_checkpointer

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
