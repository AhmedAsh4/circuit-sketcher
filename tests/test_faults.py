import pytest

from circuit_sketcher.circuit.netlist import Op
from circuit_sketcher.circuit.rules import check_rules
from circuit_sketcher.sim.client import simulate
from evals.generators.faults import generate_faults
from evals.templates import TEMPLATES

ALL = {"LED_NO_RESISTOR", "FLOATING_NODE", "NO_GROUND", "SHORT_SOURCE", "OPAMP_INPUT_FLOATING", "OVER_RATING_POWER"}


def test_deterministic():
    assert [e.id for e in generate_faults(50, seed=7)] == [e.id for e in generate_faults(50, seed=7)]
    assert [e.circuit for e in generate_faults(50, seed=7)] == [e.circuit for e in generate_faults(50, seed=7)]


def test_different_seeds_change_the_circuits():
    assert [e.circuit for e in generate_faults(50, seed=7)] != [e.circuit for e in generate_faults(50, seed=8)]


def test_fifty_examples_cover_all_codes():
    ex = generate_faults(50, seed=7)
    assert len(ex) == 50 and len({e.id for e in ex}) == 50
    assert ALL <= {c for e in ex for c in e.expected_codes}


def test_ids_follow_family_injector_index():
    for e in generate_faults(50, seed=7):
        family, injector, k = e.id.rsplit("-", 2)
        assert family == e.family and family in TEMPLATES and injector and k.isdigit()


def test_only_overload_needs_the_simulator():
    for e in generate_faults(50, seed=7):
        assert e.needs_sim == ("overload_resistor" in e.id)
        assert e.needs_sim == (e.expected_codes == ("OVER_RATING_POWER",))


def test_rules_detect_every_static_fault():
    for e in generate_faults(50, seed=7):
        if not e.needs_sim:
            assert set(e.expected_codes) <= {i.code for i in check_rules(e.circuit)}, e.id


def test_templates_are_clean():
    for name, c in TEMPLATES.items():
        assert [i for i in check_rules(c) if i.severity == "error"] == [], name


def test_a_fault_is_not_present_in_its_own_template():
    for e in generate_faults(50, seed=7):
        assert e.circuit != TEMPLATES[e.family], e.id


@pytest.mark.integration
def test_sim_faults_detected():
    sim_examples = [e for e in generate_faults(50, seed=7) if e.needs_sim]
    assert sim_examples
    for e in sim_examples:
        op = simulate(e.circuit, [Op()]).op
        assert set(e.expected_codes) <= {i.code for i in check_rules(e.circuit, op)}, e.id
