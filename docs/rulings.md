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
