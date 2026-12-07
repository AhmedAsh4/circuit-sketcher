from evals.evaluators.code import detected_expected, edit_ops, fault_fixed, rules_clean, sim_ok


def found(*codes, severity="error"):
    return {"issues": [{"code": c, "severity": severity} for c in codes]}


REF = {"expected_codes": ["NO_GROUND"], "components": []}
REF_TWO = {"expected_codes": ["NO_GROUND", "FLOATING_NODE"], "components": []}


def test_detected_expected_hit_and_miss():
    assert detected_expected(found("NO_GROUND", "FLOATING_NODE"), REF) == {"key": "detected_expected", "score": 1}
    assert detected_expected(found("FLOATING_NODE"), REF) == {"key": "detected_expected", "score": 0}
    assert detected_expected({"issues": []}, REF)["score"] == 0


def test_detected_expected_needs_every_expected_code():
    assert detected_expected(found("NO_GROUND"), REF_TWO)["score"] == 0
    assert detected_expected(found("NO_GROUND", "FLOATING_NODE"), REF_TWO)["score"] == 1


def test_rules_clean_hit_and_miss():
    assert rules_clean(found()) == {"key": "rules_clean", "score": 1}
    assert rules_clean(found("UNSUPPORTED_PART", severity="warning"))["score"] == 1
    assert rules_clean(found("NO_GROUND")) == {"key": "rules_clean", "score": 0}


def test_sim_ok_hit_and_miss():
    assert sim_ok({"issues": [], "sim_error": None}) == {"key": "sim_ok", "score": 1}
    assert sim_ok({"issues": []})["score"] == 1
    assert sim_ok({"issues": [], "sim_error": "timeout after 10 s"}) == {"key": "sim_ok", "score": 0}


def test_fault_fixed_hit_and_miss():
    assert fault_fixed(found("FLOATING_NODE"), REF) == {"key": "fault_fixed", "score": 1}
    assert fault_fixed(found(), REF)["score"] == 1
    assert fault_fixed(found("NO_GROUND"), REF) == {"key": "fault_fixed", "score": 0}
    assert fault_fixed(found("FLOATING_NODE"), REF_TWO)["score"] == 0


def test_edit_ops_counts_ops_as_a_metric():
    assert edit_ops({"ops": [1, 2]}) == {"key": "edit_ops", "score": 2}
    assert edit_ops({"ops": []})["score"] == 0
