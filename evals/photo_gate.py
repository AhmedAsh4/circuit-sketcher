"""Photo gate: can a vision model turn a circuit image into a Circuit that matches the reference netlist?

Needs GOOGLE_API_KEY (environment or .env) and a samples folder from
evals/colab/prepare_circuitformer_samples.py (images, .cir files and manifest.jsonl).

    uv run python -m evals.photo_gate --model gemini-3.8-flash --limit 50
    uv run python -m evals.photo_gate --summary-only

Results are appended to evals/data/photo_gate.jsonl (gitignored). A rerun skips samples that already
have a result for the same model, so the run can be spread over several days of free quota.
"""
import argparse
import json
import math
import time
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuit.schema import _ALLOWED_PARAMS, PINS, Circuit  # ponytail: private table, keeps the prompt in sync with the schema
from circuit_sketcher.circuit.spice_import import parse_spice_netlist

from .env import load_env

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_SAMPLES = DATA_DIR / "photo_gate"
RESULTS_FILE = DATA_DIR / "photo_gate.jsonl"
SHIP_THRESHOLD = 0.8
TOP_FAILURES = 5
STRUCTURE_ONLY_TOLERANCE = 1e12
RETRY_CODES = (429, 500, 503)
MAX_ATTEMPTS = 4
BACKOFF_SECONDS = 5.0
MAX_RESPONSE_CHARS = 8000


class ServiceBusy(Exception):
    """The API kept answering 429, 500 or 503 after retries. Not a model failure: rerun later to resume."""


def build_prompt() -> str:
    pins = "; ".join(f"{kind}: {', '.join(names)}" for kind, names in PINS.items())
    params = "\n".join(f"- {kind} params: {', '.join(sorted(keys))}" for kind, keys in _ALLOWED_PARAMS.items())
    return (
        "You read circuit diagrams. Return only JSON that matches the response schema.\n"
        "Rules:\n"
        "- schema_version is 1. Ground is the node named \"0\". Other node names are all lowercase letters, "
        "digits and underscores, at most 24 characters, for example in, out, n1. "
        "Wires join nodes: every point joined by wire gets the same node name.\n"
        "- Component ids are 1 to 3 capital letters then 1 to 3 digits and nothing after the digits, "
        "for example R1, C2, V1, D1, Q1. Rename labels like RS or C1A to R1 or C1.\n"
        f"- Kinds and their pin names: {pins}.\n"
        "- A component's params use exactly these names, never a generic key such as 'value':\n"
        f"{params}\n"
        "  Other kinds take no params.\n"
        "- Values are plain numbers in SI base units (ohms, farads, henries, volts, amperes), "
        "so 4.7 kilohm is 4700. A voltage source has dc (volts) and/or ac (amplitude). "
        "The unit is not part of the number: write 4700, not \"4.7k\".\n"
        "- Diode and LED: a is the anode and k is the cathode. An LED needs vf and if_max; use 2.0 and 0.02 "
        "when the diagram does not say.\n"
        "- Parts outside the kinds above (MOSFETs, transformers, integrated circuits) are left out of "
        "components and described briefly in unsupported.\n"
        "- Do not invent parts that are not drawn."
    )


def classify_failure(pred: Circuit, ref: Circuit) -> str:
    """Why `pred` does not match `ref`: component_count, component_kinds, values or connectivity."""
    if len(pred.components) != len(ref.components):
        return "component_count"
    if Counter(c.kind for c in pred.components) != Counter(c.kind for c in ref.components):
        return "component_kinds"
    if netlist_match(pred, ref, value_rel_tol=STRUCTURE_ONLY_TOLERANCE):
        return "values"
    return "connectivity"


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def summarize(records: list[dict]) -> dict[str, Any]:
    attempted = [r for r in records if r["status"] != "skip"]
    matches = sum(r["status"] == "match" for r in attempted)
    failures = Counter(r["failure"] for r in attempted if r["status"] != "match")
    top = sorted(failures.items(), key=lambda item: (-item[1], item[0]))[:TOP_FAILURES]
    rate = matches / len(attempted) if attempted else 0.0
    return {
        "attempted": len(attempted),
        "matches": matches,
        "rate": rate,
        "ci": wilson_interval(matches, len(attempted)),
        "skipped": len(records) - len(attempted),
        "errors": sum(r["status"] == "error" for r in attempted),
        "requests": sum(r.get("requests", 1) for r in records),
        "top_failures": top,
        "decision": "ship" if rate >= SHIP_THRESHOLD else "cut",
    }


def _ask_model(client, model: str, image: bytes, schema: dict) -> tuple[str, dict]:
    """One generate_content call with retries. Returns (response text, usage and request count)."""
    from google.genai import errors, types

    config = types.GenerateContentConfig(response_mime_type="application/json",
                                         response_json_schema=schema, temperature=0)
    contents = [types.Part.from_bytes(data=image, mime_type="image/png"), build_prompt()]
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
        except errors.APIError as err:
            if err.code not in RETRY_CODES:
                raise
            if attempt == MAX_ATTEMPTS:
                raise ServiceBusy(str(err)[:200]) from err
            time.sleep(BACKOFF_SECONDS * 2 ** (attempt - 1))
            continue
        usage = response.usage_metadata
        return response.text or "", {"requests": attempt, "tokens_in": getattr(usage, "prompt_token_count", None),
                                     "tokens_out": getattr(usage, "candidates_token_count", None)}
    raise AssertionError("unreachable")


def score_sample(client, model: str, schema: dict, sample_id: str, image: bytes, ref: Circuit) -> dict:
    record: dict[str, Any] = {"id": sample_id, "model": model, "n_ref": len(ref.components)}
    start = time.monotonic()
    try:
        text, meta = _ask_model(client, model, image, schema)
    except ServiceBusy:
        raise
    except Exception as err:  # any other API failure is recorded, not fatal
        return {**record, "status": "error", "failure": "api_error", "requests": 1, "error": str(err)[:200],
                "latency_s": round(time.monotonic() - start, 2)}
    record |= {**meta, "latency_s": round(time.monotonic() - start, 2), "response": text[:MAX_RESPONSE_CHARS]}
    try:
        pred = Circuit.model_validate_json(text)
    except ValidationError as err:
        return {**record, "status": "error", "failure": "invalid_schema", "error": str(err)[:200]}
    record["n_pred"] = len(pred.components)
    if netlist_match(pred, ref):
        return {**record, "status": "match", "failure": None}
    return {**record, "status": "mismatch", "failure": classify_failure(pred, ref)}


def _read_results() -> list[dict]:
    if not RESULTS_FILE.is_file():
        return []
    return [json.loads(line) for line in RESULTS_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]


def _append_result(record: dict) -> None:
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def _load_manifest(samples: Path) -> list[dict]:
    manifest = samples / "manifest.jsonl"
    if not manifest.is_file():
        raise SystemExit(f"{manifest} not found. Unzip the Colab output into {samples} first.")
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    return sorted(rows, key=lambda row: row["id"])


def _reference(samples: Path, sample_id: str) -> Circuit | None:
    ref = parse_spice_netlist((samples / f"{sample_id}.cir").read_text(encoding="utf-8", errors="replace"))
    return ref if ref.components and not ref.unsupported else None


def run(samples: Path, model: str, limit: int, min_interval: float) -> None:
    from google import genai

    client = genai.Client()
    schema = Circuit.model_json_schema()
    done = {r["id"] for r in _read_results() if r["model"] == model}
    todo = [row for row in _load_manifest(samples) if row["id"] not in done][:limit]
    for row in todo:
        ref = _reference(samples, row["id"])
        if ref is None:
            _append_result({"id": row["id"], "model": model, "status": "skip", "failure": "reference_unparseable",
                            "requests": 0})
            continue
        image = (samples / f"{row['id']}.png").read_bytes()
        try:
            record = score_sample(client, model, schema, row["id"], image, ref)
        except ServiceBusy as err:
            print(f"model busy or rate limited ({err}). Results so far are saved. Rerun later to resume.")
            break
        _append_result(record)
        time.sleep(min_interval)


def print_summary(model: str | None) -> None:
    records = [r for r in _read_results() if model is None or r["model"] == model]
    summary = summarize(records)
    low, high = summary["ci"]
    print(f"model: {model or 'all'}  attempted: {summary['attempted']}  skipped: {summary['skipped']}  "
          f"requests: {summary['requests']}")
    print(f"exact match: {summary['matches']}/{summary['attempted']} = {summary['rate']:.1%} "
          f"(95% CI {low:.1%} to {high:.1%})  decision: {summary['decision']}")
    for failure, count in summary["top_failures"]:
        print(f"  {failure}: {count}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", type=Path, default=DEFAULT_SAMPLES)
    parser.add_argument("--model", default="gemini-3.8-flash")
    parser.add_argument("--limit", type=int, default=50, help="new samples to score in this run")
    parser.add_argument("--min-interval", type=float, default=4.0, help="seconds between requests")
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args(argv)
    load_env()
    if not args.summary_only:
        run(args.samples, args.model, args.limit, args.min_interval)
    print_summary(args.model)


if __name__ == "__main__":
    main()
