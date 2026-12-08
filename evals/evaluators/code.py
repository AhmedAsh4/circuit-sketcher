"""Code evaluators in LangSmith function style: (outputs, reference_outputs) -> {"key", "score"}."""


def _codes(outputs: dict) -> set[str]:
    return {issue["code"] for issue in outputs["issues"]}


def detected_expected(outputs: dict, reference_outputs: dict) -> dict:
    """1 when every expected issue code was reported."""
    return {"key": "detected_expected", "score": int(set(reference_outputs["expected_codes"]) <= _codes(outputs))}


def rules_clean(outputs: dict) -> dict:
    """1 when no error-severity issue is reported."""
    return {"key": "rules_clean", "score": int(all(i["severity"] != "error" for i in outputs["issues"]))}


def sim_ok(outputs: dict) -> dict:
    """1 when the simulation ran without an error."""
    return {"key": "sim_ok", "score": int(outputs.get("sim_error") is None)}


def fault_fixed(outputs: dict, reference_outputs: dict) -> dict:
    """1 when none of the expected issue codes is still reported."""
    return {"key": "fault_fixed", "score": int(not set(reference_outputs["expected_codes"]) & _codes(outputs))}


def edit_ops(outputs: dict) -> dict:
    """How many edit ops the agent applied. A metric, not pass or fail."""
    return {"key": "edit_ops", "score": len(outputs["ops"])}
