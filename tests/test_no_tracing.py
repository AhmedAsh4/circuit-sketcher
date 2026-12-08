"""The default suite never traces to LangSmith, even when the shell has tracing turned on."""
import os

import pytest
from langsmith import utils


@pytest.fixture(scope="module", autouse=True)
def owner_shell():
    """Stands in for the owner's shell: set before the function-scoped conftest fixture runs."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("LANGSMITH_TRACING", "true")
        mp.setenv("LANGCHAIN_TRACING_V2", "true")
        mp.setenv("LANGSMITH_API_KEY", "lsv2_not_a_real_key")
        yield


def test_tracing_env_is_cleared_for_unit_tests():
    assert "LANGSMITH_TRACING" not in os.environ
    assert "LANGCHAIN_TRACING_V2" not in os.environ
    assert "LANGSMITH_API_KEY" not in os.environ
    assert not utils.tracing_is_enabled()
