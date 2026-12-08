"""Write the web gallery circuits (web/src/gallery/*.xml) from hand-built circuits.

Our own circuits, not upstream examples. Run: uv run python -m scripts.build_gallery
"""
from pathlib import Path

from circuit_sketcher.circuit.schema import Box, Circuit
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from evals.templates import TEMPLATES

OUT = Path(__file__).resolve().parent.parent / "web" / "src" / "gallery"


def _circuit(*parts: tuple[str, str, dict, dict]) -> Circuit:
    return Circuit(schema_version=1, components=[
        {"id": cid, "kind": kind, "pins": pins, "params": params} for cid, kind, pins, params in parts])


def _laid_out(c: Circuit, boxes: dict[str, tuple[int, int, int, int]]) -> Circuit:
    """Hand layout, so the gallery draws without the auto layout's crossing wires."""
    layout = {cid: Box(x1=x1, y1=y1, x2=x2, y2=y2) for cid, (x1, y1, x2, y2) in boxes.items()}
    return c.model_copy(update={"layout": layout})


# A source on the left (n at the bottom), a part across the top, a part down the right.
_LOOP = {"V1": (96, 224, 96, 96), "R1": (96, 96, 224, 96)}

GALLERY = {
    "led_no_resistor": _laid_out(_circuit(
        ("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 9}),
        ("D1", "led", {"a": "vcc", "k": "0"}, {"vf": 2, "if_max": 0.02})),
        {"V1": _LOOP["V1"], "D1": (224, 96, 224, 224)}),
    "led_ok": _laid_out(TEMPLATES["led_driver"], {**_LOOP, "D1": (224, 96, 224, 224)}),
    # A 0.1 V input on the + input, the - input left unconnected, a 10k load on the output.
    # Op-amp posts from tests/fixtures/circuitjs/pins/a_L64_r0.json: inp (256,208), inn (256,176), out (320,192).
    "opamp_floating_input": _laid_out(_circuit(
        ("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 12}),
        ("V2", "vsource", {"p": "0", "n": "vee"}, {"dc": 12}),
        ("V3", "vsource", {"p": "in", "n": "0"}, {"dc": 0.1}),
        ("U1", "opamp", {"inp": "in", "inn": "fb", "out": "out", "vcc": "vcc", "vee": "vee"}, {}),
        ("R1", "resistor", {"a": "out", "b": "0"}, {"r": 10000})),
        {"V3": (160, 272, 160, 208), "U1": (256, 192, 320, 192), "R1": (352, 192, 352, 272)}),
    "rc_lowpass": _laid_out(TEMPLATES["rc_lowpass"], {**_LOOP, "C1": (224, 96, 224, 224)}),
    # The harder five. Ids follow the order the importer numbers parts in, so a fix reads the same on the drawing.
    # 68 ohm from 9 V through a 2 V LED: about 100 mA against a 20 mA maximum.
    "led_overcurrent": _laid_out(_circuit(
        ("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 9}),
        ("R1", "resistor", {"a": "vcc", "b": "n1"}, {"r": 68}),
        ("D1", "led", {"a": "n1", "k": "0"}, {"vf": 2, "if_max": 0.02})),
        {**_LOOP, "D1": (224, 96, 224, 224)}),
    # D1 sits behind R1; D2 goes straight across the source.
    "two_led_branches": _laid_out(_circuit(
        ("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 9}),
        ("R1", "resistor", {"a": "vcc", "b": "n1"}, {"r": 470}),
        ("D1", "led", {"a": "n1", "k": "0"}, {"vf": 2, "if_max": 0.02}),
        ("D2", "led", {"a": "vcc", "k": "0"}, {"vf": 2, "if_max": 0.02})),
        {"V1": _LOOP["V1"], "D2": (192, 96, 192, 224), "R1": (256, 96, 384, 96), "D1": (384, 96, 384, 224)}),
    # LED and R2 in the collector of Q1, 5 V control through R1 whose far end stops short of the base.
    # BJT posts from tests/fixtures/circuitjs/pins/t_L32_r0.json: b (x1, y1), c (x2, y2 - 16), e (x2, y2 + 16).
    "npn_floating_base": _laid_out(_circuit(
        ("V1", "vsource", {"p": "vcc", "n": "0"}, {"dc": 5}),
        ("V2", "vsource", {"p": "ctl", "n": "0"}, {"dc": 5}),
        ("R1", "resistor", {"a": "ctl", "b": "cut"}, {"r": 1000}),
        ("R2", "resistor", {"a": "vcc", "b": "n1"}, {"r": 330}),
        ("D1", "led", {"a": "n1", "k": "coll"}, {"vf": 2, "if_max": 0.02}),
        ("Q1", "npn", {"c": "coll", "b": "base", "e": "0"}, {"beta": 100})),
        {"V1": (96, 320, 96, 96), "V2": (160, 320, 160, 240), "R1": (224, 240, 288, 240),
         "R2": (352, 96, 352, 160), "D1": (352, 160, 352, 224), "Q1": (320, 240, 352, 240)}),
    # A non-inverting amplifier of gain 11, with the foot of R2 lifted off ground.
    # Op-amp posts as in opamp_floating_input: inp (256,208), inn (256,176), out (320,192).
    "noninverting_lifted_ground": _laid_out(_circuit(
        ("V1", "vsource", {"p": "in", "n": "0"}, {"dc": 0.2}),
        ("V2", "vsource", {"p": "vcc", "n": "0"}, {"dc": 12}),
        ("V3", "vsource", {"p": "0", "n": "vee"}, {"dc": 12}),
        ("U1", "opamp", {"inp": "in", "inn": "fb", "out": "out", "vcc": "vcc", "vee": "vee"}, {}),
        ("R1", "resistor", {"a": "out", "b": "fb"}, {"r": 10000}),
        ("R2", "resistor", {"a": "fb", "b": "cut"}, {"r": 1000})),
        {"V1": (128, 272, 128, 208), "U1": (256, 192, 320, 192), "R1": (320, 112, 256, 112),
         "R2": (256, 112, 192, 112)}),
    # The LED straight across a source, and no ground anywhere.
    "led_no_ground": _laid_out(_circuit(
        ("V1", "vsource", {"p": "a", "n": "b"}, {"dc": 9}),
        ("D1", "led", {"a": "a", "k": "b"}, {"vf": 2, "if_max": 0.02})),
        {"V1": _LOOP["V1"], "D1": (224, 96, 224, 224)}),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, circuit in GALLERY.items():
        (OUT / f"{name}.xml").write_text(export_circuitjs(circuit) + "\n", encoding="utf-8")
        print(f"wrote {name}.xml")


if __name__ == "__main__":
    main()
