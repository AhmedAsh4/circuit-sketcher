import math, pytest
from circuit_sketcher.circuit.units import parse_value, format_value

@pytest.mark.parametrize("s,expected", [
    ("4k7", 4700.0), ("4.7k", 4700.0), ("10k", 1e4), ("159n", 159e-9),
    ("2.2u", 2.2e-6), ("2.2µ", 2.2e-6), ("100p", 100e-12), ("1m", 1e-3),
    ("1M", 1e6), ("1meg", 1e6), ("1MEG", 1e6), ("1G", 1e9), ("1.5", 1.5),
    ("1e-3", 1e-3), ("0", 0.0), (" 10k ", 1e4), ("10kΩ", 1e4), ("1uF", 1e-6),
    (470, 470.0), (0.5, 0.5),
])
def test_parse_value(s, expected):
    assert math.isclose(parse_value(s), expected, rel_tol=1e-12)

@pytest.mark.parametrize("bad", ["", "abc", "1k2k", "nan", "inf", float("nan"), float("inf"), "1..2", "k"])
def test_parse_value_rejects(bad):
    with pytest.raises(ValueError):
        parse_value(bad)

def test_format_value():
    assert format_value(4700.0, "Ω") == "4.7kΩ"
    assert format_value(159e-9, "F") == "159nF"
    assert format_value(1e6, "Ω") == "1MΩ"
