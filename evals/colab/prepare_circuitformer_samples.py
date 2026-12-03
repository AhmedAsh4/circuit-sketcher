"""Colab script: pick stratified sample circuits from the CircuitFormer dataset.

Selects circuits from the Hugging Face dataset ``touhid314/cktformer-dataset``
for the vision-model photo gate. Only netlists that use the supported SPICE
elements (R, C, L, V, I, D, Q with an npn/pnp model card) and have 1 to 12
components are kept. They are de-duplicated by normalized netlist content and
stratified across component-count buckets.

Run in Google Colab (or locally):

    !pip install -q huggingface_hub
    !python prepare_circuitformer_samples.py --n 200

Output zip (``<out>.zip``) contains:
    <id>.png        circuit image
    <id>.cir        SPICE netlist
    <id>.json       raw dataset metadata (only when present)
    manifest.jsonl  one JSON object per sample
    stats.json      filtering and selection counts

Only the standard library is imported at module level; huggingface_hub is
imported lazily inside the functions that need it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

REPO = "touhid314/cktformer-dataset"
REPO_TYPE = "dataset"
BUCKETS = ((3, 4), (5, 6), (7, 9), (10, 12))
MAX_COMPONENTS = 12
MAX_RETRIES = 8
BACKOFF_SECONDS = 30
SUPPORTED_ELEMENTS = frozenset("RCLVIDQ")
BJT_MODEL_TYPES = frozenset({"npn", "pnp"})
REJECTED_DIRECTIVES = (".subckt", ".include", ".inc", ".lib")
_COMMENT_RE = re.compile(r"[;$]")
_MODEL_SPLIT_RE = re.compile(r"[\s()]+")


@dataclass(frozen=True)
class Candidate:
    id: str
    n_components: int
    digest: str


def bucket_of(n: int) -> int | None:
    """Return the BUCKETS index holding ``n``, or None if outside all ranges."""
    for index, (low, high) in enumerate(BUCKETS):
        if low <= n <= high:
            return index
    return None


def _logical_lines(text: str) -> list[str]:
    """Strip comments, drop blank and ``*`` lines, join ``+`` continuations."""
    lines: list[str] = []
    for raw in text.splitlines():
        line = _COMMENT_RE.split(raw, maxsplit=1)[0].strip()
        if not line or line.startswith("*"):
            continue
        if line.startswith("+"):
            rest = line[1:].strip()
            if lines:
                lines = lines[:-1] + [f"{lines[-1]} {rest}"]
            elif rest:
                lines = [rest]
            continue
        lines = lines + [line]
    return lines


def _is_title(line: str) -> bool:
    if line.startswith("."):
        return False
    first = line.split()[0]
    return not any(ch.isdigit() for ch in first)


def _body_lines(text: str) -> list[str]:
    """Logical lines with the title line removed."""
    lines = _logical_lines(text)
    if lines and _is_title(lines[0]):
        return lines[1:]
    return lines


def _collect_models(lines: Sequence[str]) -> dict[str, str]:
    models: dict[str, str] = {}
    for line in lines:
        if not line.lower().startswith(".model"):
            continue
        tokens = [t for t in _MODEL_SPLIT_RE.split(line) if t]
        if len(tokens) >= 3:
            models = {**models, tokens[1].lower(): tokens[2].lower()}
    return models


def _has_bjt_model(line: str, models: dict[str, str]) -> bool:
    tokens = line.split()[4:]
    return any(models.get(t.lower()) in BJT_MODEL_TYPES for t in tokens)


def _element_ok(line: str, models: dict[str, str]) -> bool:
    letter = line[0].upper()
    if letter not in SUPPORTED_ELEMENTS:
        return False
    if letter == "Q":
        return _has_bjt_model(line, models)
    return True


def count_supported(text: str) -> int | None:
    """Count components if the netlist uses only supported elements, else None."""
    lines = _body_lines(text)
    models = _collect_models(lines)
    count = 0
    for line in lines:
        lowered = line.lower()
        if lowered.startswith("."):
            if lowered.split()[0] in REJECTED_DIRECTIVES:
                return None
            continue
        if not _element_ok(line, models):
            return None
        count += 1
    return count


def normalized_digest(text: str) -> str:
    """sha1 hex of the lower-cased logical lines, title removed."""
    body = "\n".join(line.lower() for line in _body_lines(text))
    return hashlib.sha1(body.encode("utf-8")).hexdigest()


def _dedupe(candidates: Sequence[Candidate]) -> list[Candidate]:
    """Keep the smallest id per digest."""
    best: dict[str, Candidate] = {}
    for cand in sorted(candidates, key=lambda c: c.id):
        if cand.digest not in best:
            best = {**best, cand.digest: cand}
    return list(best.values())


def _group_by_bucket(candidates: Sequence[Candidate]) -> list[list[Candidate]]:
    groups: list[list[Candidate]] = [[] for _ in BUCKETS]
    for cand in sorted(candidates, key=lambda c: c.id):
        index = bucket_of(cand.n_components)
        if index is not None:
            groups[index].append(cand)
    return groups


def _quotas(groups: Sequence[Sequence[Candidate]], n: int) -> list[int]:
    base = n // len(BUCKETS)
    remainder = n % len(BUCKETS)
    quotas = [base] * len(BUCKETS)
    for index, group in enumerate(groups):
        if remainder == 0:
            break
        if len(group) > base:
            quotas[index] += 1
            remainder -= 1
    return quotas


def select_samples(candidates: Sequence[Candidate], n: int, seed: int) -> list[Candidate]:
    """Deduplicate, then stratify ``n`` picks across BUCKETS with a seeded RNG."""
    groups = _group_by_bucket(_dedupe(candidates))
    available = sum(len(g) for g in groups)
    if n >= available:
        return sorted((c for g in groups for c in g), key=lambda c: c.id)
    rng = random.Random(seed)
    picked: list[Candidate] = []
    for group, quota in zip(groups, _quotas(groups, n)):
        picked = picked + rng.sample(group, min(quota, len(group)))
    chosen_ids = {c.id for c in picked}
    leftover = [c for g in groups for c in g if c.id not in chosen_ids]
    shortfall = max(0, n - len(picked))
    picked = picked + rng.sample(leftover, min(shortfall, len(leftover)))
    return sorted(picked, key=lambda c: c.id)[:n]


def _group_repo_files(files: Sequence[str]) -> dict[str, dict[str, str]]:
    """Map suffix ('.png', '.cir', '.json') -> stem -> repo path."""
    grouped: dict[str, dict[str, str]] = {".png": {}, ".cir": {}, ".json": {}}
    for name in files:
        path = Path(name)
        suffix = path.suffix.lower()
        if suffix in grouped:
            grouped[suffix][path.stem] = name
    if not grouped[".cir"]:
        raise SystemExit(f"No .cir netlists found in {REPO}; dataset layout changed?")
    if not grouped[".png"]:
        raise SystemExit(f"No .png images found in {REPO}; dataset layout changed?")
    return grouped


def _is_rate_limited(err: Exception) -> bool:
    return getattr(getattr(err, "response", None), "status_code", None) == 429


def with_backoff(call, sleep=time.sleep):
    """Run call(); on an HTTP 429 wait and retry. Downloads resume, so a retry only fetches what is missing."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return call()
        except Exception as err:
            if not _is_rate_limited(err) or attempt == MAX_RETRIES:
                raise
            wait = BACKOFF_SECONDS * attempt
            print(f"rate limited, waiting {wait}s (retry {attempt}/{MAX_RETRIES - 1})")
            sleep(wait)


def _use_colab_token() -> None:
    """If a Colab secret named HF_TOKEN exists, hand it to huggingface_hub (a token raises the rate limits)."""
    if os.environ.get("HF_TOKEN"):
        return
    try:
        from google.colab import userdata  # type: ignore[import-not-found]

        os.environ["HF_TOKEN"] = userdata.get("HF_TOKEN")
    except Exception:  # not on Colab, or no secret set: stay anonymous
        pass


def _list_repo() -> dict[str, dict[str, str]]:
    from huggingface_hub import HfApi

    return _group_repo_files(with_backoff(lambda: HfApi().list_repo_files(REPO, repo_type=REPO_TYPE)))


def _download_netlists(workdir: Path, max_workers: int) -> None:
    from huggingface_hub import snapshot_download

    with_backoff(lambda: snapshot_download(repo_id=REPO, repo_type=REPO_TYPE, allow_patterns=["*.cir"],
                                           local_dir=str(workdir), max_workers=max_workers))


def _scan_netlists(netlists: dict[str, str], images: dict[str, str], workdir: Path) -> tuple[list[Candidate], dict[str, int]]:
    """Build candidates from downloaded netlists; return them plus filter counts."""
    supported = 0
    candidates: list[Candidate] = []
    for stem, repo_path in sorted(netlists.items()):
        path = workdir / repo_path
        if not path.is_file():  # not downloaded (--skip-download with a partial download)
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        count = count_supported(text)
        if count is None or not 1 <= count <= MAX_COMPONENTS:
            continue
        supported += 1
        if stem in images:
            candidates.append(Candidate(stem, count, normalized_digest(text)))
    counts = {"netlists_total": len(netlists), "supported_only": supported, "with_image": len(candidates)}
    return candidates, counts


def _fetch(repo_path: str, workdir: Path) -> Path:
    from huggingface_hub import hf_hub_download

    return Path(with_backoff(lambda: hf_hub_download(repo_id=REPO, repo_type=REPO_TYPE, filename=repo_path,
                                                     local_dir=str(workdir))))


def _export_sample(cand: Candidate, grouped: dict[str, dict[str, str]], workdir: Path, out: Path, seed: int) -> dict[str, object]:
    shutil.copyfile(_fetch(grouped[".png"][cand.id], workdir), out / f"{cand.id}.png")
    shutil.copyfile(workdir / grouped[".cir"][cand.id], out / f"{cand.id}.cir")
    meta_path = grouped[".json"].get(cand.id)
    if meta_path is not None:
        shutil.copyfile(_fetch(meta_path, workdir), out / f"{cand.id}.json")
    return {
        "id": cand.id,
        "image": f"{cand.id}.png",
        "netlist": f"{cand.id}.cir",
        "n_components": cand.n_components,
        "bucket": bucket_of(cand.n_components),
        "digest": cand.digest,
        "seed": seed,
    }


def _per_bucket(candidates: Sequence[Candidate]) -> list[int]:
    return [len(g) for g in _group_by_bucket(candidates)]


def _build_stats(counts: dict[str, int], unique: Sequence[Candidate], chosen: Sequence[Candidate], n: int, seed: int) -> dict[str, object]:
    return {
        **counts,
        "after_dedupe": len(unique),
        "candidates_per_bucket": _per_bucket(unique),
        "selected_per_bucket": _per_bucket(chosen),
        "n_requested": n,
        "n_selected": len(chosen),
        "seed": seed,
        "repo": REPO,
    }


def _offer_colab_download(zip_path: str) -> None:
    try:
        from google.colab import files  # type: ignore[import-not-found]
    except ImportError:
        return
    files.download(zip_path)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n", type=int, default=50, help="number of samples to select")
    parser.add_argument("--seed", type=int, default=7, help="RNG seed for selection")
    parser.add_argument("--out", default="photo_gate_samples", help="output directory")
    parser.add_argument("--workdir", default="cktformer_work", help="download cache directory")
    parser.add_argument("--max-workers", type=int, default=4, help="parallel downloads; lower it if rate limited")
    parser.add_argument("--skip-download", action="store_true",
                        help="use only the netlists already in --workdir (a partial download is enough for a sample)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    workdir, out = Path(args.workdir), Path(args.out)
    _use_colab_token()
    grouped = _list_repo()
    if not args.skip_download:
        _download_netlists(workdir, args.max_workers)
    candidates, counts = _scan_netlists(grouped[".cir"], grouped[".png"], workdir)
    unique = _dedupe(candidates)
    chosen = select_samples(unique, args.n, args.seed)
    out.mkdir(parents=True, exist_ok=True)
    rows = [_export_sample(c, grouped, workdir, out, args.seed) for c in chosen]
    manifest = "".join(json.dumps(row) + "\n" for row in rows)
    (out / "manifest.jsonl").write_text(manifest, encoding="utf-8")
    stats = _build_stats(counts, unique, chosen, args.n, args.seed)
    (out / "stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    zip_path = shutil.make_archive(str(out), "zip", root_dir=str(out))
    print(json.dumps(stats, indent=2))
    print(f"zip: {zip_path}")
    _offer_colab_download(zip_path)


if __name__ == "__main__":
    main()
