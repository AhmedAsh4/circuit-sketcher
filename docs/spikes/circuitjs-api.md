# Spike A: self-hosted CircuitJS same-origin API

Date: 2026-12-01. Throwaway page: `spikes/circuitjs/index.html`. Downloaded build: `spikes/circuitjs/build/` (gitignored, recipe below).

## Summary

- The API the plan expects exists and works: `oncircuitjsloaded`, `exportCircuit`, `importCircuit`, `getCircuitAsSVG` with `onsvgrendered`, and `onanalyze`.
- **Big difference from the plan:** the current upstream build exports **XML**, not the classic `$ 1 ...` line text. `importCircuit` still accepts the classic line text, so Plan 2 can import either format but will always get XML back.
- Edit to `onanalyze` took 14.5 to 17.4 ms when the edit came from `importCircuit`. It also fires on GUI edits (drawing a part, undo).
- There is no API to select or colour an element.
- For Plan 2, build from source (`npm run build` in `ts/`, Node only) and pin a tag. The hosted build is split into 124 lazy chunks plus an entry bundle, and its file names carry content hashes.

## Which build

- Upstream `pfalstad/circuitjs1` (GPL-2.0) is now TypeScript plus Vite. The older GWT build (`sharpie7/circuitjs1`, Eclipse) is what the plan's README pointer described. It has no releases and no compiled output in the repo.
- I used the compiled build served at `https://www.falstad.com/circuit/` (folder `circuitjs117/`), because it needs no toolchain. Source for the same app: `https://github.com/pfalstad/circuitjs1` (see `ts/`, `README.md` "Building the web application").
- Files fetched into `spikes/circuitjs/build/`, 898 KB plus one 2.9 KB chunk:
  - `circuitjs.html` (832 B), `manifest.json`, `COPYING.txt` (18,092 B, from the repo)
  - `circuitjs117/circuitjs-Be1vqlxU.js`, `rolldown-runtime-B7qIzRZd.js`, `circuitjs-DVDxoNUg.js` (807 KB), `circuitjs-CnMebmWn.css`
  - `circuitjs117/font/fontello.{css,eot,woff2,woff,ttf,svg}`, `circuitjs117/images/hborder.png`
  - `circuitjs117/LEDElm-Ckn7eLDI.js` (2,901 B)
- Local edit: the Dropbox `<script>` tag was removed from `circuitjs.html` so the page loads nothing from third parties.
- Also saved but unused: the legacy GWT loader `circuitjs1/circuitjs1.nocache.js` (7,827 B), and `lz-string.min.js`.

### Lazy chunks (important for self-hosting)

The entry bundle loads every element class as its own chunk with a template-literal `import(\`./XxxElm-hash.js\`)`. There are **124 chunks, 983,453 bytes in total**, all present on the host. A static grep for quoted imports misses them. R, C, L, V, diode, BJT, op-amp, wire and ground load from the entry bundle. LED does not: without `LEDElm-Ckn7eLDI.js` the console shows `can't load element classes` and `unrecognized dump type: 162`, and `importCircuit` silently drops the LED. I fetched only that chunk. The other 123 were not fetched.

Optional files the app requests that 404 on this self-host (all non-fatal): `circuitjs117/locale/locale_en.txt`, `iframe.html` (next to `circuitjs.html`), `circuitjs117/setuplist.txt` (the examples menu, console: `Can't load circuit list!`), `service-worker.js` (registration error). The page works without them.

## Same-origin setup

```
uv run python -m http.server 8765 --bind 127.0.0.1 --directory spikes/circuitjs
```

`index.html` holds `<iframe src="build/circuitjs.html">`. In the iframe `load` handler it sets `iframe.contentWindow.oncircuitjsloaded = (sim) => {...}`. The hook fired 28 to 72 ms after the iframe load event (two page loads), so setting it in the load handler is early enough. The page also checks `contentWindow.CircuitJS1` directly in case the app finished first.

The `CircuitJS1` object has these members: `setSimRunning`, `getTime`, `getTimeStep`, `setTimeStep`, `getMaxTimeStep`, `setMaxTimeStep`, `isRunning`, `getNodeVoltage`, `setExtVoltage`, `getElements`, `getCircuitAsSVG`, `exportCircuit`, `importCircuit`, and the hook slots `onanalyze`, `onupdate`, `onsvgrendered`. Upstream `JSInterface.ts` also calls `ontimestep` and `onswitch` if set.

- `importCircuit(text, subcircuitsOnly)` returns a Promise (resolves to `undefined`). Await it.
- `getCircuitAsSVG()` returns `undefined` and delivers the SVG string through `onsvgrendered(sim, svg)`.
- Embedding query parameters in upstream README: `running`, `hideSidebar`, `hideMenu`, `editable`, `whiteBackground`, `positiveColor`, `negativeColor`, `selectColor`, `currentColor`, `startCircuit`, `cct`, `ctz`.

## Exact export text

Taken with the simulation paused (`setSimRunning(false)`) so no live state leaks into the text.

LED across a 9 V source (hand-written import: source, 470 ohm resistor, LED, wire, ground):

```
<cir f="1" ts="0.000005" ic="10.20027730826997" cb="50" pb="50" vr="5" mts="5e-11">
  <v x="96 224 96 96" f="0" wf="0" maxv="9"/>
  <r x="96 96 224 96" f="0" r="470"/>
  <LED x="224 96 224 224" f="2" mo="default-led" cr="1" cg="0" cb="0" mbc="0.01"/>
  <w x="96 224 224 224" f="0"/>
  <g x="160 224 160 256" f="0"/>
</cir>
```

RC low pass (1 kHz AC source, 1k, 159 nF):

```
<cir f="1" ts="0.000005" ic="10.20027730826997" cb="50" pb="50" vr="5" mts="5e-11">
  <v x="96 224 96 96" f="0" wf="1" fr="1000" maxv="5"/>
  <r x="96 96 224 96" f="0" r="1000"/>
  <c x="224 96 224 224" f="0" c="1.59e-7" iv="0" sr="0" vd="0"/>
  <w x="96 224 224 224" f="0"/>
  <g x="160 224 160 256" f="0"/>
</cir>
```

The classic text I imported for the RC circuit (also accepted):

```
$ 1 0.000005 10.20027730826997 50 5 50 5e-11
v 96 224 96 96 0 1 1000 5 0 0 0.5
r 96 96 224 96 0 1000
c 224 96 224 224 0 1.59e-7 0 0
w 96 224 224 224 0
g 160 224 160 256 0 0
```

An empty circuit exports as `<cir f="0" ts="0.000005" ic="1.0312258501325766" cb="50" pb="50" vr="5" mts="5e-11"/>`. Header attributes seen: `f` flags, `ts` time step, `ic` and `cb`, `pb`, `vr`, `mts` (max time step).

**Export is not stable while the simulation runs.** Attributes that hold live state change from call to call: capacitor `vd` (seen `-0.1095` and `-1.0915`), inductor `i`, op-amp `vd`, BJT `vBE`, `vBC`. Pause before exporting if the text is compared or hashed.

## Element fields

Every element has `x="x1 y1 x2 y2"` (grid coordinates of its two posts) and `f` (flags). Names below are the XML attributes in the export. "Classic" is the line format that import accepted for the same part.

| Part | Tag | Other attributes | Classic import line I used |
|---|---|---|---|
| Resistor | `r` | `r` ohms | `r x1 y1 x2 y2 flags ohms` |
| Capacitor | `c` | `c` farads, `iv` initial voltage, `sr`, `vd` live voltage | `c ... flags farads <voltdiff> <initial voltage>`: the 4th value came back as `iv` |
| Inductor | `l` | `l` henries, `ic`, `i` live current | `l ... flags henries current` |
| Voltage source | `v` | `wf` waveform (0 DC, 1 AC), `fr` frequency (omitted for DC), `maxv` amplitude | `v ... flags waveform freq maxV bias phase duty`. Bias, phase and duty were not exported at their defaults. |
| LED | `LED` | `mo` model (`default-led`), `cr` `cg` `cb` colour 0 to 1, `mbc` max brightness current | `162 ... flags model r g b maxcurrent`. Needs the lazy chunk. |
| Diode | `d` | `mo` model (`default`) | `d ... flags model` |
| BJT (NPN) | `t` | `pn` 1 for NPN, `be` beta, `mo` model, `vBE` and `vBC` live | `t ... flags pnp ? ? beta model`. The two voltages I gave as `-4.8 0.69` came back as `vBC=-4.8`, `vBE=0.69`, so check the order before relying on it. |
| Op-amp | `a` | `ma` max output, `mi` min output, `ga` gain, `vd` live | `a ... flags max min <ga fields>`. `ga` took the last value (100000). Fields not fully mapped. |
| Wire | `w` | none | `w x1 y1 x2 y2 flags` |
| Ground | `g` | none | `g x1 y1 x2 y2 flags <extra>` |

`getElements()` returns one opaque object per element with methods `getType()` (for example `VoltageElm`, `ResistorElm`, `CapacitorElm`, `WireElm`, `GroundElm`), `getInfo`, `getVoltageDiff`, `getVoltage`, `getCurrent`, `getPostCount`. `JSON.stringify` gives `{}`, so read through the methods. Example from the running RC circuit: capacitor voltage difference 3.3962 V, series current -0.0009875 A.

Posts only connect at element end points. A wire's interior does not connect to anything. My first ground sat at x=160, in the middle of a wire, and the status line showed `1 bad connection`. Ground must be at a wire end.

## SVG and coordinates

- `getCircuitAsSVG()` then `onsvgrendered(sim, svg)`: the RC circuit gave a 4,900 character string about 5 ms after the call. Root element: `<svg ... width="297" height="278">` with a black background `rect`.
- Drawing is inside `<g transform="scale(1,1) translate(-9,-40)">`. Path data uses the **same coordinates as the export**. For example the source's first segment is `d=" M 96 224 L 96 177"` and the export has the source at `x="96 224 96 96"`. So the coordinate systems match inside that group, and the group only shifts the picture so it starts near the origin. To map an export point to the SVG canvas, add the translate values, here (-9, -40). Read the translate from the string each time because it depends on the circuit's bounding box.
- The SVG has no element ids, classes or data attributes, so it cannot be hit-tested by element. Plan 2 needs to map by coordinates.

## Selecting or colouring an element

No API found for either. `CircuitJS1` has no select, highlight or colour method, and element objects only expose read methods. The embedding query parameters set global colours (`positiveColor`, `negativeColor`, `selectColor`, `currentColor`) and cannot target one element. For per-element highlight, Plan 2 will need to draw an overlay (SVG or canvas) above the iframe using the coordinate mapping above, or edit the exported XML and re-import.

## Latency and hooks

| Trigger | Result |
|---|---|
| `await importCircuit(text)` with the sim running, 5 runs (RC, LED, RC, LED, RC) | `onanalyze` fired once each, 17.4, 16.7, 16.7, 17.2, 14.5 ms after the call |
| `importCircuit` with the sim paused | no `onanalyze` |
| GUI: pick resistor tool, drag in empty canvas | `onanalyze` fired once, new `<r>` present in `exportCircuit()` |
| GUI: click Undo | `onanalyze` fired once |
| GUI: drag an existing resistor (a single synthetic drag) | nothing changed, no event (the drag likely did not register as a move) |

`onanalyze` is therefore tied to the circuit being re-analysed while running. I did not measure the GUI latency because the automation delay swamps it. `onupdate` runs every frame, and I left it off.

## Observed against the plan's checklist

- Element line field order: XML attribute names above, since export is XML.
- Do export coordinates match SVG coordinates: yes, inside the translated group.
- API to select or colour: no.
- Latency edit to `onanalyze`: about 15 to 17 ms.
- GPL notice: below.

## GPL notice text to ship

The upstream source files carry this header. It is GPL-2.0-or-later. Ship it in a visible "About" or "Licenses" page together with `COPYING.txt` (GPL v2 text), a link to the source (`https://github.com/pfalstad/circuitjs1`, the tag actually built), and a statement of any changes made.

```
Copyright (C) Paul Falstad and Iain Sharp

This file is part of CircuitJS1.

CircuitJS1 is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 2 of the License, or
(at your option) any later version.

CircuitJS1 is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with CircuitJS1.  If not, see <http://www.gnu.org/licenses/>.
```

Consequence for Plan 2: CircuitJS runs inside an iframe as a separate program, so it is distributed as GPL software with its source offered. The Circuit Sketcher code (MIT) talks to it only through the iframe API. This is a licensing reading, not legal advice. Anything modified in CircuitJS itself (including my removal of the Dropbox tag) must be published under GPL.

## Recommendations for Plan 2

1. Build from source with `npm run build` in `ts/` (Node, no Java) at a pinned tag, and serve the resulting `dist/` from the same origin as the app. That removes the hash-name drift and the 124-chunk hand-collection.
2. Treat the XML export as the format to parse. Accept classic text only if a source needs it.
3. Pause the sim before reading `exportCircuit()` if the text is compared.
4. Map export coordinates to the SVG by reading the `translate(...)` of the first `<g>`.
5. Plan an overlay for element highlighting, because there is no API.
6. Ground and any post must sit on element end points.

## Example corpus

Run on 2026-12-03 against build `602b43a`: `uv run python -m scripts.export_cjs_examples`, then `uv run pytest -m corpus -v -s`. The examples are the 373 files in the checkout's `ts/public/circuits/`. They are not committed.

- All 373 loaded and exported from the browser.
- 372 import without error. One is over the 400-element cap.
- 32 are fully supported, and all 32 round-trip: `import(export(import(x)))` matches `import(x)`.
- The first run found an importer bug: entries with no position failed the import. These are the scope `o`, slider `adj`, hint `h` and model definitions (`mm`, `rlm`, `ccm`, `tm`, `clm`, `dm`). They are now skipped. The fixture is `divider_extras.xml`.

Top unsupported tags, shown as elements (examples). Classes are from the checkout's `getDumpType` / `getXmlDumpType`.

| Tag | Class | Elements | Examples |
|---|---|---|---|
| `x` | TextElm (text label) | 217 | 56 |
| `L` | LogicInputElm | 199 | 74 |
| `R` | rail with a waveform other than DC | 176 | 142 |
| `M` | LogicOutputElm | 168 | 68 |
| `ln` | LabeledNodeElm | 164 | 17 |
| `O` | OutputElm | 152 | 126 |
| `f` | MosfetElm | 149 | 48 |
| `rw` | RoutedWireElm | 86 | 10 |
| `And` | AND gate | 73 | 16 |
| `Nand` | NAND gate | 60 | 13 |

Candidates for a later plan, each in more than 10% of examples (37 or more):

- `R` with AC and other waveforms (38%). Only DC rails import today.
- `O` output labels (34%). These draw nothing electrical.
- `L` and `M` logic in/out (20%, 18%).
- `x` text (15%). This draws nothing electrical.
- `f` MOSFETs (13%).

`x` and `O` could be ignored like scopes, since neither changes the netlist. The output label `O` does add a post, though, so it needs its own look first.
