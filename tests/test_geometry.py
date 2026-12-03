import json
from pathlib import Path

import pytest

from circuit_sketcher.circuitjs.geometry import posts

PINS = sorted((Path(__file__).parent / "fixtures" / "circuitjs" / "pins").glob("*.json"))


def test_every_orientation_was_observed():
    assert len(PINS) == 48


@pytest.mark.parametrize("path", PINS, ids=lambda p: p.stem)
def test_posts_match_observation(path):
    obs = json.loads(path.read_text(encoding="utf-8"))
    x1, y1 = 400, 400
    got = posts(obs["tag"], x1, y1, x1 + obs["dx"], y1 + obs["dy"], obs["flags"])
    assert {pin: [x - x1, y - y1] for pin, (x, y) in got.items()} == obs["posts"]


def test_zero_length_rejected():
    with pytest.raises(ValueError):
        posts("a", 10, 10, 10, 10, 0)
