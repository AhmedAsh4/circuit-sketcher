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
- 2026-12-03: The negative hidden op-amp supply points from ground to `vn_<id>` with dc = -mi, the same orientation as a hand-built split supply, so `noninverting_amp` matches `TEMPLATES["noninverting"]` with no sources dropped. Done in Task 7 so exports round-trip.
- 2026-12-03: The BJT import test uses hand-written XML with `pn` and `be`, the names in the spike's captured NPN export, rather than a new fixture.
- 2026-12-03: An imported rail's layout box runs from its post to its far end, reversed from the XML, so the export draws it as a `v` whose ground end is not on the rail's node.
- 2026-12-03: Export folds a visible source into the op-amp's `ma`/`mi` when it runs from ground to a node that only op-amp supply pins use; otherwise `ma`/`mi` default to 15 and -15.
- 2026-12-03: An AC-only source (no `sine`) exports with `fr=1000`, since CircuitJS needs a frequency and the schema has none.
- 2026-12-03: Kinds with no CircuitJS mapping (`isource`, `timer555`) and pulse sources make export raise ValueError rather than drop a part silently.
- 2026-12-03: `pnp` exports as `pn=-1`; a missing `beta` exports as `be=100`.
- 2026-12-03: LEDs export with `f="2"`, the flags every captured LED has. Multi-pin parts export with flags 0, so a mirrored import comes back unmirrored with the same netlist.
- 2026-12-03: Auto layout puts two-pin parts vertically on a 128 px grid, 8 per row, below any kept layout; BJTs and op-amps go on their own row below.
- 2026-12-03: The upstream page registers `service-worker.js`, which the build does not ship, so every load logs a 404. The export e2e test listens for console errors only after load. Revisit when the web shell (Task 10) embeds the build.
- 2026-12-03: The example corpus is `ts/public/circuits/` in the pinned checkout (373 files, the build's example menu). The checkout's `auto-tests/` circuits are upstream test inputs, not examples.
- 2026-12-03: The corpus check is one test that collects every failure and prints the summary, not one test per file, so `-s` prints one summary.
- 2026-12-03: The importer skips a fixed set of no-position entries: `o`, `adj` and `h` (captured in `divider_extras.xml`) and the model tags `mm`, `rlm`, `ccm`, `tm`, `clm`, `dm` (seen in the corpus). Any other entry with no position is still an import error, so a malformed part is never dropped silently.
- 2026-12-03: `led_ok` is recaptured with LED max current 0.02 (was 0.01, from the spike's LED line). With `if_max = mbc` as the plan maps it, 9 V through 470 ohms (14.9 mA) was over a 10 mA rating, so the plan's "led_ok gives no issues" could not hold. 0.02 is the importer default and the plan's hand-built `if_max`. `test_led_params` now expects 0.02.
- 2026-12-03: The 413 limit applies to the whole JSON body at `MAX_BYTES`, as the plan says. JSON escaping of the XML's quotes makes the largest accepted circuit a little smaller than `MAX_BYTES`.
- 2026-12-03: The rate limit keys on `request.client.host`. In the deploy, uvicorn's `--proxy-headers --forwarded-allow-ips 127.0.0.1` fills it from Caddy's `X-Forwarded-For`; a forwarded header from any other peer is ignored. The API tests run the app behind the same `ProxyHeadersMiddleware`.
- 2026-12-03: `run_check` skips the sim when the circuit has no `vsource` or `isource`, giving `sim_ok = False` with no error, the same as for a static error.
- 2026-12-03: The sim executor has 8 threads. A sim past its budget keeps its thread until the worker client's 12 s timeout.
- 2026-12-03: The API serves no OpenAPI docs pages (`docs_url`, `redoc_url`, `openapi_url` off), since the app has two routes and no public API users.
- 2026-12-03: A body that is not JSON with a string `circuitjs` gets a 422 with a plain `detail`, like an unreadable circuit.
- 2026-12-03: The rate limiter drops refilled buckets once it tracks over 10,000 clients, so its memory stays bounded.
- 2026-12-03: The Vite template was scaffolded in a scratch folder and copied in, since `web/` already held the CircuitJS build. Demo content was dropped. The template's `oxlint` setup stays.
- 2026-12-03: The iframe src is `/circuitjs/<entry>?cct=`. With no start circuit, CircuitJS loads its default example after `CircuitJS1` is ready, which replaced the first gallery import. An empty `cct` makes it read an empty circuit before the API exists.
- 2026-12-03: The Vite dev server binds 127.0.0.1, by the same IPv6 rule as the worker URL.
- 2026-12-03: Upstream's production `main.ts` registers `service-worker.js`, which only upstream's `dist.sh` generates, so every load logs one console error (a 404 under Caddy, an HTML MIME error under Vite). Left as is, so the build stays "one patch" as the About copy says. Without a worker there is no offline cache, which this app does not want. Open question for the owner.
- 2026-12-03: The gallery circuits carry hand layouts in `scripts/build_gallery.py`. Auto layout drew them with crossing diagonal wires.
- 2026-12-03: The About page opens in the side panel from a header link. There is no router for one extra view. The source link points at the pinned commit, since upstream has no tags.
- 2026-12-03: The web unit tests run in Node with fake iframes, so no jsdom dependency was added.
- 2026-12-03: The web tests use `happy-dom` (owner's choice) for `DOMParser`, set per file so the other tests stay on Node.
- 2026-12-03: The check loop counts requests sent, not triggers. CircuitJS calls `onanalyze` more than once per change, and a trigger with an unchanged drawing used to drop the answer already in flight. Only a new request aborts the old one.
- 2026-12-03: The live-check e2e measures its 1 s deadlines on the page's own clock (Date.now when `CircuitJS1` is set, and when each list item appears). Playwright's polling added about 0.5 to 2 s.
- 2026-12-03: The live-check e2e points `SIM_WORKER_URL` at the API itself (no `/simulate`, an instant 404). A closed port takes about 2 s to refuse on Windows.
- 2026-12-03: The sim-off note shows whenever `sim.ok` is false with components drawn, as the plan defines it. That includes a sim skipped because of a static error, so its copy "Simulation unavailable" can overstate. Open question.
- 2026-12-03: `vite preview` gets the same `/api` proxy; `API_TARGET` overrides the target for the e2e test.
- 2026-12-03: The sim-worker publishes `127.0.0.1:8001` from the production compose file. A port on an `internal` network cannot be published, so the worker also joins a bridge with IP masquerade off, which gives the host a way in and the worker no route out. Not yet verified: Docker is not running on the dev PC, so the no-egress check runs on the VM after the first deploy.
- 2026-12-03: The compose file pins `name: circuit-sketcher` and `deploy.sh` passes `-p circuit-sketcher`, so each release folder drives the same worker container instead of starting a second one on the same port.
- 2026-12-03: `deploy.sh` installs the Caddyfile and the API unit on every deploy, from the checkout it runs in, not `bootstrap.sh`. `bootstrap.sh` is piped in with `bash -s` and has no repo files, and a rollback to a ref older than `deploy/` would have none either.
- 2026-12-03: `bootstrap.sh` adds a `caddy.service` drop-in with `EnvironmentFile=/etc/circuit-sketcher/env`, since Caddy reads `{$SITE_HOST}` from its own environment.
- 2026-12-03: The API venv uses `UV_LINK_MODE=copy` and a Python outside `/home`, so nothing in it points under `/home`, which the unit hides with `ProtectHome=yes`.
- 2026-12-05: `bootstrap.sh` has uv install Python 3.12 into `/opt/uv-python`, and `deploy.sh` builds the venv with only that Python and no downloads, so the API does not depend on the image's Python (the first VM was Ubuntu 22.04, which has no `python3.12` package). uv is already a dependency; a deadsnakes PPA would have been a new third-party apt source.
- 2026-12-06: On the VM, the worker could not open TCP connections out (1.1.1.1:443 and 8.8.8.8:53 timed out), but DNS lookups resolved through Docker's embedded DNS, which forwards from the host. The worker now uses `dns: [192.0.2.1]`, an unrouted address, and lookups fail. The earlier hostlink ruling's unverified no-egress check is now verified on the VM.
- 2026-12-06: The first Micro VM was created with a console-generated key the owner did not keep, and an OCI instance's SSH key cannot be changed after launch. It was replaced by a new E2.1.Micro, `circuit-sketcher` (Ubuntu 24.04, AD-1, FD-3), launched with the `cs-vm` public key. The old VM was terminated and its boot volume deleted, at the owner's request.
- 2026-12-05: The VCN's default security list now allows TCP 80 and 443 from anywhere (stateful). Its older rules (SSH from anywhere, UDP 12203 and 12300, TCP 25565) predate this project and were left as they were.
- 2026-12-03: The deploy smoke check calls Caddy on the VM with `curl --resolve <host>:443:127.0.0.1`, so it tests TLS and routing without depending on the cloud NAT looping the VM's own public IP back. It retries health for up to 90 s while Caddy gets its first certificate.
- 2026-12-03: The deploy user (the SSH login) owns `/srv/circuit-sketcher`; the `circuit` service user only reads it. Root steps go through `sudo`.
- 2026-12-03: shellcheck is not installed on the dev PC, so the scripts were checked with `bash -n`.
- 2026-12-05: v0 deploys to a VM.Standard.E2.1.Micro (1 GB, Always Free; owner's choice). Ampere A1 was out of capacity in all three fault domains of the single-AD home region (Abu Dhabi), and Free Tier accounts cannot add regions.
- 2026-12-05: `deploy.sh` builds the web app and CircuitJS on the owner's PC from a clean `git archive` of the ref and ships `web/dist`. The VM needs no Node. The pinned CircuitJS build is reused when `VERSION` matches this checkout's. The plan had the VM build them; the Micro VM runs out of memory doing so.
- 2026-12-05: `bootstrap.sh` adds a 2 GB swap file for the Micro VM's `uv sync` and `docker build`.
- 2026-12-05: The current Always Free A1 allowance is 1,500 OCPU hours and 9,000 GB hours a month (2 OCPU / 12 GB running), checked on Oracle's Always Free page; an A1 VM must stay at that size or below.
