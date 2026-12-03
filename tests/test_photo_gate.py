import pytest

from evals.photo_gate import classify_failure, summarize, wilson_interval


def rc(make, r="1k", c="159n", c_pins=None):
    return make([("V1", "vsource", {"p": "in", "n": "0"}, {"ac": 1}),
                 ("R1", "resistor", {"a": "in", "b": "out"}, {"r": r}),
                 ("C1", "capacitor", c_pins or {"a": "out", "b": "0"}, {"c": c})])


def test_missing_or_extra_part_is_a_count_error(make):
    extra = make([("V1", "vsource", {"p": "in", "n": "0"}, {"ac": 1}), ("R1", "resistor", {"a": "in", "b": "out"}, {"r": "1k"}),
                  ("C1", "capacitor", {"a": "out", "b": "0"}, {"c": "159n"}), ("R2", "resistor", {"a": "out", "b": "0"}, {"r": "1k"})])
    assert classify_failure(extra, rc(make)) == "component_count"


def test_wrong_kind_is_a_kind_error(make):
    wrong = make([("V1", "vsource", {"p": "in", "n": "0"}, {"ac": 1}), ("R1", "resistor", {"a": "in", "b": "out"}, {"r": "1k"}),
                  ("L1", "inductor", {"a": "out", "b": "0"}, {"l": "159n"})])
    assert classify_failure(wrong, rc(make)) == "component_kinds"


def test_same_parts_wired_differently_is_a_connectivity_error(make):
    assert classify_failure(rc(make, c_pins={"a": "in", "b": "0"}), rc(make)) == "connectivity"


def test_right_wiring_wrong_number_is_a_value_error(make):
    assert classify_failure(rc(make, r="2k"), rc(make)) == "values"


def test_wilson_interval():
    low, high = wilson_interval(40, 50)
    assert low == pytest.approx(0.670, abs=0.005) and high == pytest.approx(0.887, abs=0.005)
    assert wilson_interval(0, 0) == (0.0, 1.0)
    assert wilson_interval(50, 50)[1] == pytest.approx(1.0)


def record(status, failure=None, requests=1):
    return {"id": "x", "status": status, "failure": failure, "requests": requests}


def test_summary_rate_failures_and_decision():
    records = ([record("match")] * 8 + [record("mismatch", "values")] * 1 + [record("mismatch", "connectivity")]
               + [record("skip", "reference_unparseable", requests=0)])
    s = summarize(records)
    assert s["attempted"] == 10 and s["matches"] == 8 and s["rate"] == 0.8 and s["decision"] == "ship"
    assert s["skipped"] == 1 and s["requests"] == 10
    assert s["top_failures"] == [("connectivity", 1), ("values", 1)]


def test_summary_counts_errors_as_failures_and_cuts_below_threshold():
    records = [record("match")] * 3 + [record("error", "invalid_schema")] * 2 + [record("mismatch", "values")] * 2
    s = summarize(records)
    assert s["rate"] == pytest.approx(3 / 7) and s["decision"] == "cut"
    assert s["top_failures"][0] in (("invalid_schema", 2), ("values", 2))


def test_summary_keeps_only_five_failure_types():
    kinds = ["a", "b", "c", "d", "e", "f", "g"]
    s = summarize([record("mismatch", k) for k in kinds])
    assert len(s["top_failures"]) == 5


def test_empty_summary_does_not_divide_by_zero():
    s = summarize([])
    assert s["attempted"] == 0 and s["rate"] == 0.0 and s["decision"] == "cut"


class _AlwaysBusy:
    def __init__(self, code):
        from google.genai import errors
        self.models = self
        self.calls = 0
        self._error = errors.APIError(code, {"error": {"message": "busy"}})

    def generate_content(self, **kwargs):
        self.calls += 1
        raise self._error


@pytest.mark.parametrize("code", [429, 503])
def test_exhausted_retries_stop_the_run_instead_of_counting_a_failure(monkeypatch, make, code):
    from evals import photo_gate

    monkeypatch.setattr(photo_gate.time, "sleep", lambda s: None)
    client = _AlwaysBusy(code)
    with pytest.raises(photo_gate.ServiceBusy):
        photo_gate.score_sample(client, "m", {}, "x", b"png", rc(make))
    assert client.calls == photo_gate.MAX_ATTEMPTS


def test_a_client_error_is_recorded_as_a_failure_not_a_stop(monkeypatch, make):
    from evals import photo_gate

    monkeypatch.setattr(photo_gate.time, "sleep", lambda s: None)
    record = photo_gate.score_sample(_AlwaysBusy(400), "m", {}, "x", b"png", rc(make))
    assert record["status"] == "error" and record["failure"] == "api_error"


def test_prompt_names_every_parameter_key_the_schema_accepts():
    from circuit_sketcher.circuit.schema import _ALLOWED_PARAMS
    from evals.photo_gate import build_prompt

    prompt = build_prompt()
    for kind, keys in _ALLOWED_PARAMS.items():
        for key in keys:
            line = next((l for l in prompt.splitlines() if f"{kind} params:" in l or f"{kind} takes" in l), "")
            assert key in line, (kind, key)
    assert "value" in prompt and "never" in prompt.lower()  # tells the model not to use a generic 'value' key
