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
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, circuit in GALLERY.items():
        (OUT / f"{name}.xml").write_text(export_circuitjs(circuit) + "\n", encoding="utf-8")
        print(f"wrote {name}.xml")


if __name__ == "__main__":
    main()
