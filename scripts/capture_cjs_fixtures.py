"""Capture CircuitJS XML exports of our own small circuits into tests/fixtures/circuitjs/.

Each case is hand-written classic line text. The script imports it into the built CircuitJS,
pauses the sim, exports and saves the XML. Run:
    uv run python scripts/capture_cjs_fixtures.py [case ...]
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from scripts.cjs_browser import import_and_export, open_sim, serve_public

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "circuitjs"
HEADER = "$ 1 0.000005 10.20027730826997 50 5 50 5e-11\n"
GROUND = "g 96 224 96 256 0 0\n"
RETURN = "w 96 224 224 224 0\n"

# Classic lines used below. v: flags waveform freq maxV bias phase duty. 162: LED.
# s: switch, flags position momentary. 404: fuse, flags resistance i2t heat blown.
# R: rail (one post), same fields as v. a: op-amp, flags max min.
CASES = {
    # LED max current 0.02 so the 14.9 mA through 470 ohms is within its rating (if_max = mbc).
    "led_ok": "v 96 224 96 96 0 0 40 9 0 0 0.5\nr 96 96 224 96 0 470\n"
              "162 224 96 224 224 2 default-led 1 0 0 0.02\n" + RETURN + GROUND,
    "led_no_resistor": "v 96 224 96 96 0 0 40 9 0 0 0.5\nw 96 96 224 96 0\n"
                       "162 224 96 224 224 2 default-led 1 0 0 0.01\n" + RETURN + GROUND,
    "rc_lowpass_ac": "v 96 224 96 96 0 1 1000 5 0 0 0.5\nr 96 96 224 96 0 1000\n"
                     "c 224 96 224 224 0 1.59e-7 0 0\n" + RETURN + GROUND,
    "divider_dc": "v 96 224 96 96 0 0 40 10 0 0 0.5\nr 96 96 224 96 0 10000\n"
                  "r 224 96 224 224 0 10000\n" + RETURN + GROUND,
    # divider_dc plus a scope on R1, a slider on R1's resistance and a hint: entries with no position.
    "divider_extras": "v 96 224 96 96 0 0 40 10 0 0 0.5\nr 96 96 224 96 0 10000\n"
                      "r 224 96 224 224 0 10000\n" + RETURN + GROUND
                      + "o 1 64 0 4099 10 0.05 0 2 1 3\n& 1 0 1000 101000 Resistance\nh 1 1 2\n",
    "dc_source_with_bias": "v 96 224 96 96 0 0 40 5 1.5 0 0.5\nr 96 96 224 96 0 1000\n"
                           "w 224 96 224 224 0\n" + RETURN + GROUND,
    "rail_5v": "R 224 96 224 48 0 0 40 5 0 0 0.5\nr 224 96 224 224 0 1000\ng 224 224 224 256 0 0\n",
    "switch_open": "v 96 224 96 96 0 0 40 5 0 0 0.5\ns 96 96 224 96 0 1 false\n"
                   "r 224 96 224 224 0 1000\n" + RETURN + GROUND,
    "switch_closed": "v 96 224 96 96 0 0 40 5 0 0 0.5\ns 96 96 224 96 0 0 false\n"
                     "r 224 96 224 224 0 1000\n" + RETURN + GROUND,
    "unsupported_middle": "v 96 224 96 96 0 0 40 5 0 0 0.5\nr 96 96 224 96 0 1000\n"
                          "404 224 96 352 96 0 1 1 0 false\nr 352 96 352 224 0 1000\n"
                          "w 96 224 352 224 0\n" + GROUND,
    # Op-amp rails +-12 V, input 0.1 V, R1 10k from out to inn, R2 1k from inn to ground.
    # Posts from tests/fixtures/circuitjs/pins/a_L64_r0.json: inp (256,208), inn (256,176), out (320,192).
    "noninverting_amp": "a 256 192 320 192 0 12 -12 100000\n"
                        "v 128 272 128 208 0 0 40 0.1 0 0 0.5\nw 128 208 256 208 0\ng 128 272 128 304 0 0\n"
                        "w 256 176 256 112 0\nr 256 112 320 112 0 10000\nw 320 112 320 192 0\n"
                        "r 256 112 192 112 0 1000\ng 192 112 192 144 0 0\n",
}

# Current through the last resistor with the sim running, to tell open from closed.
_RESISTOR_CURRENT = """async (text) => {
    await window.CircuitJS1.importCircuit(text, false);
    window.CircuitJS1.setSimRunning(true);
    await new Promise(r => setTimeout(r, 300));
    const rs = window.CircuitJS1.getElements().filter(e => e.getType() === "ResistorElm");
    return rs[rs.length - 1].getCurrent();
}"""


def main(names: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with serve_public() as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        frame = open_sim(page, base)
        for name in names or CASES:
            text = HEADER + CASES[name]
            if name.startswith("switch_"):
                print(f"{name}: resistor current {frame.evaluate(_RESISTOR_CURRENT, text):.6g} A")
            xml = import_and_export(frame, text)
            (OUT / f"{name}.xml").write_text(xml + "\n", encoding="utf-8")
            print(f"{name}: {len(xml)} chars")
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1:])
