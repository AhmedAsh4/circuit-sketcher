"""Export every upstream CircuitJS example circuit as XML, for the corpus test.

Loads each example from the pinned checkout into the built CircuitJS, pauses the sim and
exports. Writes build/cjs-examples/<name>.xml and manifest.json ({name: true | error text}).
Run: uv run python -m scripts.export_cjs_examples
"""
import json
import sys

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from scripts.cjs_browser import ROOT, import_and_export, open_sim, serve_public

EXAMPLES = ROOT / "build" / "circuitjs-src" / "ts" / "public" / "circuits"
OUT = ROOT / "build" / "cjs-examples"


def main() -> int:
    if not EXAMPLES.is_dir():
        print(f"no examples at {EXAMPLES}: run scripts/build_circuitjs.py first", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, bool | str] = {}
    with sync_playwright() as p, serve_public() as base:
        page = p.chromium.launch().new_page()
        frame = open_sim(page, base)
        for path in sorted(EXAMPLES.glob("*.txt")):
            try:
                xml = import_and_export(frame, path.read_text(encoding="utf-8", errors="replace"))
            except PlaywrightError as err:
                manifest[path.stem] = str(err).splitlines()[0]
                frame = open_sim(page, base)  # a failed import can leave the sim in a bad state
                continue
            if not xml.lstrip().startswith("<cir"):
                manifest[path.stem] = "export is not <cir> XML"
                continue
            (OUT / f"{path.stem}.xml").write_text(xml, encoding="utf-8")
            manifest[path.stem] = True
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    ok = sum(v is True for v in manifest.values())
    print(f"exported {ok} of {len(manifest)} examples to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
