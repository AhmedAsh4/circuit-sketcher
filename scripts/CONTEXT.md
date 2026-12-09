# scripts/ - build, capture, replay and brand tooling

Helper scripts run offline during development and builds; not imported by `src/circuit_sketcher/`.

| Path | What it holds |
|---|---|
| `build_circuitjs.py` | Clones pinned `third_party/circuitjs` ref, applies patch, builds into `web/public/circuitjs/` |
| `build_gallery.py`, `export_cjs_examples.py`, `capture_cjs_fixtures.py` | Generate example schematics and CircuitJS test fixtures |
| `cjs_browser.py`, `probe_cjs_pins.py` | Playwright CircuitJS host helpers used by scripts and e2e tests |
| `record_replay.py`, `rerender_replays.py` | Record and refresh deterministic replay JSON files in `replays/` |
| `render_brand_assets.py`, `brand/og.html` | Render `og-image.png`, `apple-touch-icon.png`, and `favicon.ico` from HTML/SVG using Playwright and self-hosted fonts |
