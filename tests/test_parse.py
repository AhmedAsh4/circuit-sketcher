import pytest

from circuit_sketcher.sim.parse import Plot, parse_raw_ascii, sim_result


def test_parse_ac(fixture_text):
    plots = parse_raw_ascii(fixture_text("rc_ac.raw"))
    assert len(plots) == 1
    assert plots[0].complex and "frequency" in plots[0].variables
    assert len(plots[0].data["frequency"]) == 351
    assert plots[0].data["v(out)"][0] == pytest.approx(complex(0.99999900, -0.0010461), rel=1e-2)


def test_parse_op_gives_real_values_by_lowercase_name(fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("led_op.raw")))
    assert r.ac is None and r.tran is None
    assert r.op["v(vcc)"] == pytest.approx(9.0)
    assert 1.9 < r.op["v(n1)"] < 2.2
    assert 0.013 < r.op["@d_d1[id]"] < 0.016
    assert all(k == k.lower() for k in r.op)


def test_parse_tran(fixture_text):
    r = sim_result(parse_raw_ascii(fixture_text("astable_tran.raw")))
    assert r.tran is not None and not r.tran.complex
    assert len(r.tran.data["time"]) == 2008
    assert len(r.tran.data["v(out)"]) == 2008


def test_parse_several_plots_in_one_file(fixture_text):
    text = fixture_text("led_op.raw") + fixture_text("rc_ac.raw")
    r = sim_result(parse_raw_ascii(text))
    assert r.op is not None and r.ac is not None and r.tran is None


def test_plot_is_a_plain_value():
    p = Plot(name="Operating Point", complex=False, variables=("v(a)",), data={"v(a)": [1 + 0j]})
    assert p.data["v(a)"][0] == 1


def test_truncated_file_is_rejected(fixture_text):
    text = fixture_text("led_op.raw")
    with pytest.raises(ValueError):
        parse_raw_ascii(text[: text.index("Values:") + len("Values:\n0\t\t9.0")])


def test_empty_text_gives_no_plots():
    assert parse_raw_ascii("") == []
