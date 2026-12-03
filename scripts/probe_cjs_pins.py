"""Find BJT (`t`) and op-amp (`a`) post positions by observing the running CircuitJS.

No upstream source is read. For each orientation the probe:
1. places the part, then a 1 Mohm resistor from every grid point near it to its own rail
   at a distinct voltage, and matches each terminal's getVoltage(n) to one grid point;
2. names the terminals by behaviour: for the BJT, the base/collector/emitter assignment with
   the largest collector to base current ratio; for the op-amp, the output is the terminal
   that drives current, and the inp/inn assignment is the one that swings the output high.
Writes tests/fixtures/circuitjs/pins/<tag>_L<length>_<rotation>[m].json.
Run: uv run python -m scripts.probe_cjs_pins --flags-scan   (which flag bits move posts)
     uv run python -m scripts.probe_cjs_pins
"""
import itertools
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from scripts.cjs_browser import open_sim, serve_public

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "circuitjs" / "pins"
HEADER = "$ 1 0.000005 10.20027730826997 50 5 50 5e-11\n"
ORIGIN = (400, 400)
GRID, REACH = 8, 72
FAR = 3000  # rails sit far away so their resistors never touch the part
# variants: (flags, file suffix). The --flags-scan run showed bit 1 mirrors both parts and
# bit 2 narrows the op-amp's inputs; no other bit below 128 moved a post.
PARTS = {
    "t": {"line": "t {x1} {y1} {x2} {y2} {f} 1 0 0 100 default", "lengths": (32, 64),
          "variants": ((0, ""), (1, "m"))},
    "a": {"line": "a {x1} {y1} {x2} {y2} {f} 15 -15 100000", "lengths": (64, 96),
          "variants": ((0, ""), (1, "m"), (2, "s"), (3, "ms"))},
}
ROTATIONS = {"r0": (1, 0), "r90": (0, 1), "r180": (-1, 0), "r270": (0, -1)}

_SETTLE = """async (text) => {
    await window.CircuitJS1.importCircuit(text, false);
    window.CircuitJS1.setSimRunning(true);
    await new Promise(r => setTimeout(r, 600));
    window.CircuitJS1.setSimRunning(false);
    const els = window.CircuitJS1.getElements();
    const part = els[0];
    const n = part.getPostCount();
    return {
        type: part.getType(), posts: n,
        volts: [...Array(n).keys()].map(i => part.getVoltage(i)),
        others: els.slice(1).map(e => ({type: e.getType(), v0: e.getVoltage(0),
                                        v1: e.getPostCount() > 1 ? e.getVoltage(1) : null,
                                        i: e.getCurrent()})),
    };
}"""


def rail(x: int, y: int, volts: float) -> str:
    return f"R {x} {y} {x} {y - 16} 0 0 40 {volts!r} 0 0 0.5\n"


def part_line(tag: str, coords: tuple[int, int, int, int], flags: int) -> str:
    x1, y1, x2, y2 = coords
    return PARTS[tag]["line"].format(x1=x1, y1=y1, x2=x2, y2=y2, f=flags) + "\n"


def find_posts(frame, tag: str, coords: tuple[int, int, int, int], flags: int) -> list[tuple[int, int]]:
    """Grid point of each terminal, in getVoltage index order."""
    x1, y1, x2, y2 = coords
    xs = range(min(x1, x2) - REACH, max(x1, x2) + REACH + 1, GRID)
    ys = range(min(y1, y2) - REACH, max(y1, y2) + REACH + 1, GRID)
    candidates = list(itertools.product(xs, ys))
    volts = [1.0 + 0.001 * k for k in range(len(candidates))]
    text = HEADER + part_line(tag, coords, flags)
    for (x, y), v in zip(candidates, volts):
        text += f"r {x} {y} {x + FAR} {y + FAR} 0 1000000\n" + rail(x + FAR, y + FAR, v)
    seen = frame.evaluate(_SETTLE, text)
    resistors = seen["others"][0::2]
    found = []
    for n, vn in enumerate(seen["volts"]):
        # A terminal that draws current shares its node with the resistor's near end; one that
        # draws none (an op-amp input) sits exactly at its rail's voltage.
        hits = [p for p, r, v in zip(candidates, resistors, volts)
                if (r["i"] != 0 and vn in (r["v0"], r["v1"])) or vn == v]
        if len(hits) != 1:
            sys.exit(f"{tag} {coords} flags={flags}: terminal {n} reached {len(hits)} candidate points; "
                     f"getPostCount() = {seen['posts']}. Stopping instead of guessing.")
        found.append(hits[0])
    return found


def name_bjt(frame, coords, flags, posts) -> dict[str, tuple[int, int]]:
    best, best_ratio = None, -1.0
    for order in itertools.permutations(range(3)):
        text = HEADER + part_line("t", coords, flags) + "".join(
            rail(*posts[i], v) for i, v in zip(order, (0.65, 5.0, 0.0)))
        currents = [o["i"] for o in frame.evaluate(_SETTLE, text)["others"]]
        ratio = abs(currents[1]) / max(abs(currents[0]), 1e-18)
        if ratio > best_ratio:
            best, best_ratio = order, ratio
    return dict(zip(("b", "c", "e"), (posts[i] for i in best)))


def driven_terminal(frame, coords, flags, posts) -> int:
    """The op-amp output is the terminal whose 1 Mohm resistor carries the most current."""
    text = HEADER + part_line("a", coords, flags)
    for k, (x, y) in enumerate(posts):
        text += f"r {x} {y} {x + FAR} {y + FAR} 0 1000000\n" + rail(x + FAR, y + FAR, 1.0 + 0.1 * k)
    currents = [o["i"] for o in frame.evaluate(_SETTLE, text)["others"][0::2]]
    return max(range(3), key=lambda k: abs(currents[k]))


def name_opamp(frame, coords, flags, posts) -> dict[str, tuple[int, int]]:
    out = driven_terminal(frame, coords, flags, posts)
    ox, oy = posts[out]
    best, best_v = None, float("-inf")
    for p, n in itertools.permutations([i for i in range(3) if i != out]):
        text = (HEADER + part_line("a", coords, flags) + rail(*posts[p], 1.0) + rail(*posts[n], 0.0)
                + f"r {ox} {oy} {ox + FAR} {oy + FAR} 0 10000\n"
                + f"g {ox + FAR} {oy + FAR} {ox + FAR} {oy + FAR + 16} 0 0\n")
        v_out = frame.evaluate(_SETTLE, text)["volts"][out]
        if v_out > best_v:
            best, best_v = (p, n), v_out
    return {"inp": posts[best[0]], "inn": posts[best[1]], "out": posts[out]}


def flags_scan(frame) -> None:
    """Print post positions for each single flag bit at r0, to learn which bit mirrors."""
    for tag, spec in PARTS.items():
        coords = (*ORIGIN, ORIGIN[0] + spec["lengths"][0], ORIGIN[1])
        for flags in (0, 1, 2, 4, 8, 16, 32, 64):
            posts = find_posts(frame, tag, coords, flags)
            print(tag, f"flags={flags}", [(x - ORIGIN[0], y - ORIGIN[1]) for x, y in posts], flush=True)


def probe_all(frame) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for tag, spec in PARTS.items():
        for length in spec["lengths"]:
            for rot, (ux, uy) in ROTATIONS.items():
                for flags, suffix in spec["variants"]:
                    coords = (*ORIGIN, ORIGIN[0] + ux * length, ORIGIN[1] + uy * length)
                    posts = find_posts(frame, tag, coords, flags)
                    named = name_bjt(frame, coords, flags, posts) if tag == "t" else name_opamp(frame, coords, flags, posts)
                    rel = {pin: [x - ORIGIN[0], y - ORIGIN[1]] for pin, (x, y) in named.items()}
                    doc = {"tag": tag, "dx": ux * length, "dy": uy * length, "flags": flags, "posts": rel}
                    name = f"{tag}_L{length}_{rot}{suffix}.json"
                    (OUT / name).write_text(json.dumps(doc) + "\n", encoding="utf-8")
                    print(name, rel, flush=True)


def main(argv: list[str]) -> None:
    with serve_public() as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        frame = open_sim(browser.new_page(), base)
        if "--flags-scan" in argv:
            flags_scan(frame)
        else:
            probe_all(frame)
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1:])
