# Day-1 verification record

Fill every line. Anything `not available` is copied into "Open items" at the bottom.

Filled in on 2026-12-03 from public pages, not from the account UI. Where a number came from a third party, or where pages disagree, the line says so. Items marked "needs account check" are in "Owner checks, due before Plan 7". Decisions taken on these items are in [docs/rulings.md](../rulings.md).

## 1. LangSmith free plan (Developer)

Source for the first three rows: the plan comparison table at https://www.langchain.com/pricing (checked 2026-12-03). Screenshots could not be taken: the checks below are from the pricing page, not from a signed-in account.

| Feature | Status (`available` / `not available`) | Screenshot path |
|---|---|---|
| Online evaluators | `not available` per the pricing table ("Create offline and online evals" is not ticked for Developer). A search summary and some blogs say it is available, so needs account check | none (no account access) |
| Alerts | not found in the pricing table, so needs account check | none (no account access) |
| Annotation queues | `available` (annotation queue (human feedback) is ticked for Developer) | none (no account access) |
| Evaluator alignment ("Create from labeled data" / "Align Evaluator") | `not available`: the pricing page FAQ says Tuned Evaluators are in public beta for Plus and Cloud Enterprise in the US only | none (no account access) |

## 2. Model quotas and terms

Gemini free tier, Flash model chosen:

- Model name: `gemini-3.8-flash` (also measured: `gemini-3.1-flash-lite`). Both list "Free of charge" for input and output on the free tier.
- RPM: not published in the docs. Google now shows per-project limits only in AI Studio (https://aistudio.google.com/rate-limit). Needs account check.
- RPD: same, needs account check.
- TPM: same, needs account check.
- Observed: two full runs of `gemini-3.1-flash-lite` (53 images each, 67 and 80 requests including retries) completed without stopping for quota. The retries were not logged by status code, so this does not prove no 429 occurred. `gemini-3.8-flash` returned 503 "high demand" on every attempt over about 90 minutes on 2026-12-01.
- Data-use statement: on the free tier, content is used to improve Google's products ("Used to improve our products": Yes for free tier, No for paid tier). That covers prompts and uploaded images, so user photos sent on the free tier would be used by Google. Use the paid tier for anything users upload.
- Source URL and date checked: https://ai.google.dev/gemini-api/docs/pricing and https://ai.google.dev/gemini-api/docs/rate-limits, 2026-12-03.

Groq free tier:

- RPM: 30 (for `qwen/qwen3.8-27b`)
- RPD: 1,000
- TPM: 8,000
- TPD: 200,000
- Caveat: these four numbers come from search results that quote Groq's rate limits page and from aggregator sites. The table did not render in my fetch of the official page, and the page says it shows base limits and that exact limits are on the account's limits page (https://console.groq.com/settings/limits). Needs account check.
- Model that accepts images: `qwen/qwen3.8-27b` (multimodal). Image limit 20 MB per request, at most 3 images per request, each image counts as 2,048 input tokens. At 8,000 TPM that is only a few image requests per minute.
- Source URL and date checked: https://console.groq.com/docs/rate-limits and https://console.groq.com/docs/vision, 2026-12-03.

## 3. Dataset licenses

| Dataset | License text | URL | Netlists included (yes/no) | Samples with netlists |
|---|---|---|---|---|
| CGHD | Zenodo record: Creative Commons Attribution 4.0 International. The Hugging Face mirror disagrees: its README says CC BY-SA 3.0 and its metadata says cc-by-3.0. Use the stricter reading (attribution and share-alike) until the authors clarify. | https://zenodo.org/records/15333233 (a newer version exists), mirror https://huggingface.co/datasets/lowercaseonly/cghd | yes, for some images, in LTspice ASC format (not SPICE) | not counted. Needs the 4.87 GB zip unpacked to count `.asc` files |
| Sketch2Sim | no dataset licence found. The arXiv page's CC BY 4.0 covers the paper, not the data | https://arxiv.org/abs/2610.28836 | unknown. The paper describes 1,000 hand-drawn RLC circuits annotated for components, text and characters. No public data repository found | n/a |
| CircuitFormer | none stated in the dataset README | https://huggingface.co/datasets/touhid314/cktformer-dataset | yes, SPICE `.cir` for 33,889 circuits (62 textbooks) | n/a |
| Masala-CHAI | no dataset licence found. The arXiv page's CC BY 4.0 covers the paper, not the data. Source figures are textbook schematics, which may carry their own copyright | https://arxiv.org/abs/2411.14299 | yes, SPICE netlists, about 7,500 schematics from 10 textbooks by the paper. A 2026 audit counts 6,371 images with 6,069 paired netlists. Repository URL not found | n/a |

Dataset chosen for the photo gate (Task 11): CircuitFormer (60 samples drawn, 53 scored). CGHD, the hand-drawn set, was not tested. Because CircuitFormer states no licence, its images stay local and gitignored, and only aggregate numbers are published (see `docs/spikes/photo-gate.md`).

## 4. LangSmith trace overage price

- Price per trace beyond the free 5k: $2.50 per 1,000 base traces (14-day retention), so $0.0025 per trace. Extended traces cost more. This figure is from third-party pricing guides; the official pricing page only says "pay as you go" and hides the rate in a calculator. Other sources quote older or different rates, so needs account check (Settings, Billing).
- Source URL and date checked: https://www.langchain.com/pricing (plan, 5k included, no static rate), third-party https://inference.net/content/langsmith-pricing/, 2026-12-03.

## Task 9 results (filled in after Step 7)

- Experiment URL: https://smith.langchain.com/o/8940dda6-429e-422a-9588-e32b7c9988f9/datasets/22ab01a7-a955-478e-a626-23e7dffdb155/compare?selectedSessions=c624dd88-0cc1-4956-bb6d-b437d2a2507e (experiment `rules-baseline-e7856109`, dataset `rule-faults`, 50 examples)
- `detected_expected` mean: 1.0 (50 of 50)
- `sim_ok` mean: 0.7 overall (35 of 50). Per family:
  - `divider`: 9 of 12
  - `led_driver`: 12 of 15
  - `noninverting`: 4 of 8
  - `rc_highpass`: 4 of 6
  - `rc_lowpass`: 6 of 9
  - Failures: every `short_source` example (expected by the plan), plus one `noninverting` `detach_pin` and one `noninverting` `lift_ground` example. The plan lists only `short_source` and `lift_ground`, so the `noninverting` `detach_pin` failure is outside its list.
- SDK evaluator signature notes: langsmith 0.16.3. Plain functions `(outputs, reference_outputs) -> {"key", "score"}` work as documented, no adaptation needed. `Client.list_runs` is deprecated (removal after Jan 31, 2027) and only used in a throwaway check, not in the repo scripts.

## Task 6 worker checks (production compose file, run 2026-12-03)

- No egress: `docker compose exec sim-worker python -c "urllib.request.urlopen('https://example.com', timeout=3)"` failed with `URLError: Temporary failure in name resolution`.
- Environment: the only variable name matching KEY, TOKEN, SECRET or PASS is `GPG_KEY`, set by the `python:3.12-slim` base image. It is a public fingerprint used to verify Python releases, not a secret, and the simulation child process does not receive it. Accepted as an exception to the plan's literal "no variable containing KEY" check.
- Container settings (from `docker inspect`): read-only root filesystem, 1 CPU, 512 MiB memory, 64 processes, tmpfs `/tmp` and `/work`, internal network with no gateway, no published ports.
- arm64: `docker buildx build --platform linux/arm64 sim-worker` succeeds.
- Integration tests with the worker up: 8 passed.

## Owner checks, due before Plan 7

- [ ] LangSmith online evaluators: pricing table says not available on Developer, other sources say available. Check in the account.
- [ ] LangSmith alerts: not in the pricing table. Check in the account.
- [ ] LangSmith evaluator alignment (Tuned Evaluators): not available on Developer per the pricing page. Confirm in the account.
- [ ] Screenshots for section 1: none taken (no signed-in access).
- [ ] Gemini free-tier RPM, RPD and TPM for `gemini-3.8-flash`: copy from https://aistudio.google.com/rate-limit.
- [ ] Groq free-tier limits: confirm on the account limits page.
- [ ] LangSmith overage price: confirm in Settings, Billing.

## Open items

- Gemini free tier uses content to improve Google products: do not send user uploads on the free tier.
- CGHD: licence mismatch between Zenodo and Hugging Face, and the count of samples with `.asc` netlists is unknown.
- Sketch2Sim and Masala-CHAI: no dataset licence or repository found.
- Worker image: the base image sets a public `GPG_KEY` variable, which the plan's literal "no KEY variable" check would flag. Accepted as harmless, see [docs/rulings.md](../rulings.md).
