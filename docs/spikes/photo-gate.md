# Photo gate spike (Task 11)

Question: can a vision model turn a circuit image into a `Circuit` that matches the reference netlist, well enough to ship photo import in week 8?

Rule from the plan: ship if exact match is at least 80%, otherwise cut.

## Decision

**Cut for now.** The only model that could be measured, `gemini-3.1-flash-lite`, matched 7 of 53 (13.2%, 95% CI 6.5% to 24.8%). That is far below 80%.

Two things limit how much this number says, and both are in the section "What this does not show":
- The stronger model, `gemini-3.8-flash`, could not be tested. It returned 503 "high demand" on every attempt across about 90 minutes.
- The reference netlists in this dataset are noisy, so the raw rate understates the model.

Treat "cut" as "not demonstrated", not as "proven impossible". A rerun on `gemini-3.8-flash` and a test on hand-drawn images (CGHD) would change how much weight this deserves.

## Samples

- Dataset: CircuitFormer, `touhid314/cktformer-dataset` on Hugging Face (33,889 circuits, printed textbook figures with SPICE netlists). No licence is stated, so the images stay local and gitignored. Only the numbers below are published.
- Filter (`evals/colab/prepare_circuitformer_samples.py`): netlists that use only R, C, L, V, I, D and Q (with an npn or pnp model card), 1 to 12 parts, with an image, de-duplicated by normalised netlist text.
- The filter ran on 7,040 of the 33,889 netlists (21%), because downloading all of them was slow and 60 samples do not need them all. 1,011 passed the filter, 997 after de-duplication.
- 60 samples were drawn with seed 7, 15 from each size bucket (3 to 4, 5 to 6, 7 to 9, 10 to 12 parts).
- 7 of the 60 have a reference the real SPICE importer cannot read (for example expression values), so they were skipped. **53 were scored.**

## Method

- Model: `gemini-3.1-flash-lite`, image plus one prompt, `response_json_schema` set to `Circuit.model_json_schema()`, temperature 0.
- Score: `netlist_match` (graph isomorphism on the circuit, values within 1%). A miss is classed as part count, part kinds, values or connectivity.
- Resume file: `evals/data/photo_gate.jsonl` (gitignored).

## Results

| Run | Prompt | Matches | Rate | 95% CI | Requests |
|---|---|---|---|---|---|
| 1 | first version | 3 / 53 | 5.7% | 1.9% to 15.4% | 67 |
| 2 | names the schema parameter keys | 7 / 53 | 13.2% | 6.5% to 24.8% | 80 |

Run 1 failed mostly on my own prompt: it never said the parameter keys are `r`, `c` and `l`, so the model wrote `value` and our validator rejected 41 of 53 outputs. Run 2 fixes that (one fix, no further tuning, to avoid fitting the prompt to these 53 images).

Run 2, five most common failure types:

| Failure | Count |
|---|---|
| part count differs | 22 |
| output rejected by the schema validator | 10 |
| same parts, wired differently | 8 |
| wrong part kinds | 4 |
| right wiring, wrong value | 2 |

Matches by number of reference parts: 3 to 4 parts 1/14, 5 to 6 parts 4/13, 7 to 9 parts 0/12, 10 to 12 parts 2/14. Mean latency was about 21 s per image, about 1,400 input and 560 output tokens.

## What this does not show

1. **Reference noise.** I opened three of the 22 part-count failures. All three were dataset artifacts, not model errors:
   - A figure with two panels (a and b); the netlist covers only panel (a). The model read both.
   - An RC filter with open input terminals; the netlist adds a voltage source that is not drawn. The model's two parts (R and C) were arguably right.
   - A slide with a series and a parallel circuit; the netlist covers the series one. The model read both.
   Other references contain zero-volt dummy sources added for measurement. I did not re-score against corrected references, so the 13.2% is a lower bound and I cannot say by how much.
2. **Printed figures, not photos.** These are clean textbook images. Hand-drawn or photographed circuits should score lower, not higher.
3. **One model, one prompt.** `gemini-3.8-flash` returned 503 on the first sample on every attempt. The runner now stops and saves progress on 429, 500 and 503 instead of scoring them as failures, so a rerun resumes cleanly:
   `uv run python -m evals.photo_gate --model gemini-3.8-flash --limit 60`
4. **CGHD not tested.** The plan also names CGHD (hand-drawn, LTspice `.asc` netlists). That needs a 4.87 GB download and an ASC reader, or about 30 hand-labelled images. Not done.
5. **Parts outside the schema.** Relays, ICs and MOSFETs are outside the app's component kinds, so some images cannot match even in principle.

## Recommendation

Do not plan photo import for week 8 on this evidence. If photo import matters, the cheapest next checks are, in order: rerun `gemini-3.8-flash` when it is available (one command, about 25 minutes), then hand-label about 30 real photos, which also removes the reference-noise problem. Neither is needed to finish Plan 1.
