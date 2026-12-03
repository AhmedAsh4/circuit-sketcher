import pytest

from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from evals.templates import TEMPLATES
from scripts.cjs_browser import import_and_export, open_sim, serve_public

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def base():
    with serve_public() as url:
        yield url


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_export_loads_in_circuitjs(page, base, name):
    frame = open_sim(page, base)
    # Listen only after load: every load logs a 404 for upstream's service-worker.js (see rulings).
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    back = import_and_export(frame, export_circuitjs(TEMPLATES[name]))
    assert errors == []
    assert netlist_match(import_circuitjs(back).circuit, TEMPLATES[name])
