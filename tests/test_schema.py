import copy

import pytest
from pydantic import ValidationError

from circuit_sketcher.circuit.schema import Circuit
from tests.conftest import LED


def test_valid_circuit_normalizes_values():
    c = Circuit.model_validate(LED)
    assert c.component("R1").params["r"] == 470.0
    assert c.nodes() == {"vcc", "n1", "0"}


@pytest.mark.parametrize("mutate,field", [
    (lambda d: d["components"][1].update(id="r1"), "id"),
    (lambda d: d["components"][1].update(id="R1 0 x"), "id"),
    (lambda d: d["components"][1]["pins"].update(b="N1"), "pins"),
    (lambda d: d["components"][1]["pins"].update(b="n1\n.control"), "pins"),
    (lambda d: d["components"][1]["params"].update(r="1k\n.control"), "params"),
    (lambda d: d["components"][1]["params"].update(r=float("nan")), "params"),
    (lambda d: d["components"][1]["params"].update(r=-5), "params"),
    (lambda d: d["components"][1]["params"].pop("r"), "params"),
    (lambda d: d["components"][1]["pins"].pop("b"), "pins"),
    (lambda d: d["components"][1].update(kind="memristor"), "kind"),
    (lambda d: d["components"][2].update(id="R1"), "duplicate"),
    (lambda d: d["components"][0]["params"].clear(), "vsource"),
])
def test_invalid_circuits_rejected(mutate, field):
    d = copy.deepcopy(LED)
    mutate(d)
    with pytest.raises(ValidationError) as e:
        Circuit.model_validate(d)
    assert field in str(e.value).lower()


@pytest.mark.parametrize("mutate,field", [
    (lambda d: d["components"][1].update(id="R1\n"), "components.1.id"),
    (lambda d: d["components"][1]["pins"].update(b="n1\n"), "components.1.pins.b"),
    (lambda d: d["components"][1]["params"].update(bogus=1), "params['bogus']"),
    (lambda d: d["components"][1]["pins"].update(c="n1"), "pins must be exactly: a, b"),
])
def test_other_injection_shapes_rejected(mutate, field):
    d = copy.deepcopy(LED)
    mutate(d)
    with pytest.raises(ValidationError) as err:
        Circuit.model_validate(d)
    assert field in str(err.value)


def test_hidden_unknown_id_rejected():
    d = {**copy.deepcopy(LED), "hidden": ["V9"]}
    with pytest.raises(ValidationError, match="hidden"):
        Circuit.model_validate(d)


def test_hidden_known_id_accepted():
    assert Circuit.model_validate({**copy.deepcopy(LED), "hidden": ["V1"]}).hidden == ("V1",)
