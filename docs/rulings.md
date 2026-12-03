# Rulings

One line per judgment call: date, what was decided, and why.

## Plan 1

- 2026-12-03: `GPG_KEY` in the worker image is a public fingerprint from the `python:3.12-slim` base image, not a secret. It is not passed to ngspice.
- 2026-12-03: Photo gate gets one prompt fix and then no more tuning, so the prompt does not overfit the 53 images.
- 2026-12-03: `docs/verify/day1.md` was filled from public pages. The account checks are still pending, listed under "Owner checks, due before Plan 7".
- 2026-12-03: Use `127.0.0.1` instead of `localhost`, because the IPv6-first lookup costs about 2 s per request on Windows.
- 2026-12-03: The photo-gate filter ran on 21% of the dataset, because 60 samples did not need the full download.
- 2026-12-03: The Plan 1 review ran on Opus 5.5 because Fable 5.2 needed credits.
- 2026-12-03: `spiceinit` is replaced by `SPICE_ASCIIRAWFILE=1`, which ngspice reads from the environment. The child process gets only `PATH` and that variable.
- 2026-12-03: `spice_import` node-name collisions and the first-line title rule stay as they are. Only the cut photo path uses them.
- 2026-12-03: The photo path is cut. It scored 7 of 53 (13.2%) on gemini-3.1-flash-lite, against an 80% bar.

## Plan 2

- 2026-12-03: Cause of the `noninverting` `detach_pin` sim failure: not a singular matrix. Detaching R2 leaves a voltage follower, and the op-amp subcircuit's hard `max`/`min` clip at gain 1e5 never converges at 100% feedback (every plain follower failed .op). The same model made `noninverting` `lift_ground-1` fail. The owner chose to fix it in Plan 2.
- 2026-12-03: The op-amp subcircuit now clips with `tanh`, which has a nonzero slope everywhere, so Newton converges for followers. All four noninverting fault examples now simulate.
- 2026-12-03: The op-amp subcircuit adds a 1 uV input offset that decays over 1 us. With symmetric rails, the astable's .op lands on its unstable middle point and the smooth model would sit there forever in .tran; the kick starts oscillation deterministically. It moves .op results by at most about 1 uV times the closed-loop gain.
- 2026-12-03: The op-amp fix is its own commit, ahead of the Task 0 docs commit, so the code change is not hidden in a docs commit.
- 2026-12-03: CircuitJS ref is commit `602b43a` (newest `master`, "5.0.6ts"). Upstream has no tags or releases, so the plan's fallback applies.
- 2026-12-03: The patch removes only the Dropbox `<script>` line. The HTML comment above it stays, so the patch is exactly one removed line.
- 2026-12-03: The build script copies `COPYING.txt`, `NOTICE.md`, the patch and `VERSION` into `web/public/circuitjs/`, so the license, source link and changes ship with the build.
- 2026-12-03: The upstream build also writes its example circuits under `circuitjs/circuits/`. They are served (GPL, with the build) but never committed, since `web/public/circuitjs/` is gitignored.
- 2026-12-03: Browser helpers shared by e2e tests and the capture and probe scripts live in `scripts/cjs_browser.py` (static server, host page with the iframe, import then export). Not in the plan's file list; it is internal test tooling, not a public interface.
- 2026-12-03: The build script sets `core.autocrlf=false` in the fetched checkout so the patch applies the same on Windows and Linux.
- 2026-12-03: Captured names (Task 5): bias attribute `bias`; rail tag `R` with `maxv`, one post at (x1,y1); switch tag `s` with position `p`, where `p="0"` carried 5 mA (closed) and `p="1"` carried 0 A (open). The fuse used for `unsupported_middle` exports as tag `Fuse`.
- 2026-12-03: An absent switch `p` is read as 0 (closed), the position CircuitJS starts a new switch in.
- 2026-12-03: A missing value attribute (`r`, `c`, `l`, `maxv`, AC `fr`) or a bad number is an import error (422), not a guessed default. Only `bias` (0), LED `mbc` (0.02) and switch `p` have defaults, because CircuitJS omits them at their defaults.
- 2026-12-03: Sources and rails with a waveform other than DC (0) or AC (1) are imported as unsupported parts, not guessed.
- 2026-12-03: A drawn value the schema rejects (for example a 0 ohm resistor) makes the whole import fail with a plain 422 message, not a silent drop.
- 2026-12-03: Node names count only posts that touch a part, an unsupported part or a ground, so a wire with a loose end does not use up a name.
- 2026-12-03: Probe flag scan: bit 1 mirrors both the BJT and the op-amp; bit 2 narrows the op-amp's inputs from +-16 to +-8. So the probe also covers the narrow op-amp (flags 2 and 3), giving 48 observation files named `<tag>_L<length>_<rotation>[m][s].json` (two lengths per part) instead of the plan's `<tag>_<orientation>.json`.
- 2026-12-03: Diagonal BJTs and op-amps were not probed. `geometry.posts` applies the same perpendicular formula and rounds to whole pixels.
- 2026-12-03: The schema now lets `npn` and `pnp` take a positive `beta`, because the plan maps `be` to `beta`. The netlist still uses its fixed BJT model (BF=200), not `beta`.
- 2026-12-03: The op-amp gain `ga` is not imported. The netlist's op-amp model has a fixed gain of 1e5.
- 2026-12-03: Hidden op-amp supply nodes are `vp_<id>` and `vn_<id>` with the op-amp id in lowercase (`vp_u1`), as the plan names them.
- 2026-12-03: FLOATING_NODE skips a node when every part on it is hidden, and leaves hidden ids out of an issue's components. NO_GROUND still sees the ground that hidden supplies reach, since the plan limits the hidden rule to SHORT_SOURCE and FLOATING_NODE.
- 2026-12-03: `noninverting_amp` vs `TEMPLATES["noninverting"]`: both sides drop their supply sources before `netlist_match`, because the template's vee source points the other way (0 to vee at +12 against vn_u1 to 0 at -12).
- 2026-12-03: The BJT import test uses hand-written XML with `pn` and `be`, the names in the spike's captured NPN export, rather than a new fixture.
