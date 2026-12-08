"""The owner's live steps read .env; the default test run never does."""
import os

import pytest

import evals.env as env_module


def test_load_env_reads_the_file_and_keeps_existing_values(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("# a comment\nQUICKFIX_MODEL='groq:x'\nFALLBACK_MODEL=\nKEEP=from-file\n", encoding="utf-8")
    monkeypatch.delenv("QUICKFIX_MODEL", raising=False)
    monkeypatch.delenv("FALLBACK_MODEL", raising=False)
    monkeypatch.setenv("KEEP", "from-shell")
    env_module.load_env(path)
    assert os.environ["QUICKFIX_MODEL"] == "groq:x"
    assert "FALLBACK_MODEL" not in os.environ and os.environ["KEEP"] == "from-shell"


def test_missing_live_vars_names_each_unset_variable(monkeypatch):
    calls = []
    monkeypatch.setattr(env_module, "load_env", lambda *a: calls.append(a))
    monkeypatch.delenv("QUICKFIX_MODEL", raising=False)
    monkeypatch.setenv("FALLBACK_MODEL", "groq:y")
    assert env_module.missing_live_vars() == ["QUICKFIX_MODEL"]
    assert calls, "missing_live_vars loads .env before it looks"


def test_record_replay_main_loads_env(monkeypatch):
    import scripts.record_replay as rr
    calls = []
    monkeypatch.setattr(rr, "load_env", lambda *a: calls.append(a))
    assert rr.main(["no_such_circuit"]) == 2
    assert calls


def test_live_run_skip_names_the_missing_variable(monkeypatch):
    import tests.e2e.test_live_run as live
    monkeypatch.delenv("BASE_URL", raising=False)
    monkeypatch.setattr(live, "missing_live_vars", lambda: ["FALLBACK_MODEL"])
    with pytest.raises(pytest.skip.Exception, match="FALLBACK_MODEL"):
        live.require_live_env()
