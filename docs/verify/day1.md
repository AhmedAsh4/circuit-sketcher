# Day-1 verification record

Fill every line. Anything `not available` is copied into "Open items" at the bottom.

## 1. LangSmith free plan (Developer)

| Feature | Status (`available` / `not available`) | Screenshot path |
|---|---|---|
| Online evaluators | | |
| Alerts | | |
| Annotation queues | | |
| Evaluator alignment ("Create from labeled data" / "Align Evaluator") | | |

## 2. Model quotas and terms

Gemini free tier, Flash model chosen:

- Model name:
- RPM:
- RPD:
- TPM:
- Data-use statement:
- Source URL and date checked:

Groq free tier:

- RPM:
- RPD:
- TPM:
- Model that accepts images:
- Source URL and date checked:

## 3. Dataset licenses

| Dataset | License text | URL | Netlists included (yes/no) | Samples with netlists |
|---|---|---|---|---|
| CGHD | | | | |
| Sketch2Sim | | | | n/a |
| CircuitFormer | | | | n/a |
| Masala-CHAI | | | | n/a |

Dataset chosen for the photo gate (Task 11):

## 4. LangSmith trace overage price

- Price per trace beyond the free 5k:
- Source URL and date checked:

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

## Open items

-
