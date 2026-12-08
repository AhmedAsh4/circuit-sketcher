"""Round trip of every upstream CircuitJS example, exported by scripts/export_cjs_examples.py."""
from collections import Counter
from pathlib import Path

import pytest

from circuit_sketcher.circuit.match import netlist_match
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import CircuitJSImportError, import_circuitjs
from tests.layout_metrics import diagonals

pytestmark = pytest.mark.corpus

CORPUS = Path(__file__).resolve().parents[2] / "build" / "cjs-examples"
_SIZE_CAP_WORDS = ("too large", "too many")


def test_every_example_imports_and_round_trips():
    files = sorted(CORPUS.glob("*.xml"))
    if not files:
        pytest.skip("no corpus: run `uv run python -m scripts.export_cjs_examples`")
    failures, over_cap, supported, tags, examples_with = [], 0, 0, Counter(), Counter()
    for path in files:
        try:
            first = import_circuitjs(path.read_text(encoding="utf-8")).circuit
        except CircuitJSImportError as err:
            if any(w in str(err) for w in _SIZE_CAP_WORDS):
                over_cap += 1
            else:
                failures.append(f"{path.stem}: import: {err}")
            continue
        found = [label.split(" at (")[0] for label in first.unsupported]
        tags.update(found)
        examples_with.update(set(found))
        if found:
            continue
        supported += 1
        try:
            out = export_circuitjs(first)
            if not netlist_match(import_circuitjs(out).circuit, first):
                failures.append(f"{path.stem}: round trip does not match")
            drawn = set(diagonals(path.read_text(encoding="utf-8")))
            if any(w not in drawn for w in diagonals(out)):
                failures.append(f"{path.stem}: a routed wire fell back to a diagonal")
        except ValueError as err:
            failures.append(f"{path.stem}: round trip: {err}")
    print(f"\ncorpus: {len(files)} examples, {supported} fully supported, {over_cap} over a size cap")
    print("top unsupported tags (elements, examples): " + ", ".join(
        f"{tag} ({n}, {examples_with[tag]})" for tag, n in tags.most_common(10)))
    assert failures == [], f"{len(failures)} failures:\n" + "\n".join(failures)
