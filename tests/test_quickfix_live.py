"""Live smoke test for the Quick Fix agent. Needs QUICKFIX_MODEL, FALLBACK_MODEL and the API keys, from .env
or the environment.

Run with: uv run pytest -m network tests/test_quickfix_live.py -v
"""
import pytest

from circuit_sketcher.agents.models import fallback_model, primary_model
from circuit_sketcher.agents.quickfix import build_quickfix, run_quickfix
from circuit_sketcher.check import check_circuit
from circuit_sketcher.circuit.edits import apply_edits
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from evals.env import missing_live_vars

pytestmark = pytest.mark.network


@pytest.fixture(autouse=True)
def live_env():
    """Read .env here, not at import: collection imports this module on every run."""
    missing = missing_live_vars()
    if missing:
        pytest.fail(f"{', '.join(missing)} not set. Put it in .env (gitignored) or the environment.")


def test_led_without_resistor_gets_a_fix(fixture_text):
    circuit = import_circuitjs(fixture_text("circuitjs/led_no_resistor.xml")).circuit
    issues = check_circuit(circuit, sim=None).issues
    assert "LED_NO_RESISTOR" in [i.code for i in issues]

    proposal = run_quickfix(build_quickfix(primary_model(), fallback_model()), circuit, issues, None, sim=None)

    assert proposal is not None
    fixed = apply_edits(circuit, proposal.ops)
    assert "LED_NO_RESISTOR" not in [i.code for i in check_circuit(fixed, sim=None).issues]
