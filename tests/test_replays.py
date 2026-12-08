"""Recorded replays: the anonymous endpoint, the recorder's pure parts, and every committed file."""
import copy
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from circuit_sketcher.api import app as app_module
from circuit_sketcher.api.replays import REPLAYS_DIR, load_replays
from circuit_sketcher.api.sse import sse
from circuit_sketcher.check import check_circuit
from circuit_sketcher.circuit.edits import EditError
from circuit_sketcher.circuitjs.xml_export import export_circuitjs
from circuit_sketcher.circuitjs.xml_import import import_circuitjs
from circuit_sketcher.graph.graph import FIXED
from scripts import record_replay, rerender_replays
from tests import layout_metrics

LED_FAULT = "circuitjs/led_no_resistor.xml"
LABEL = "Replay of a real run"


def _replay(gallery_id="led_no_resistor", t_ms=(0, 100, 250)):
    names = ["node", "issues", "done"]
    data = [{"name": "check"}, {"issues": []}, {"outcome": FIXED, "edits": []}]
    return {"gallery_id": gallery_id, "recorded_at": "2026-12-07", "model": "test-model",
            "events": [{"t_ms": t, "event": n, "data": d} for t, n, d in zip(t_ms, names, data)]}


def _write(directory, replay):
    (directory / f"{replay['gallery_id']}.json").write_text(json.dumps(replay), encoding="utf-8")


def _events(resp) -> list[tuple[str, dict]]:
    out = []
    for block in resp.text.split("\n\n"):
        if block.strip():
            lines = dict(line.split(": ", 1) for line in block.split("\n"))
            out.append((lines["event"], json.loads(lines["data"])))
    return out


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("LIVE_RUNS", raising=False)  # replays never need it
    _write(tmp_path, _replay())
    slow = _replay("slow")
    slow["events"] = [{"t_ms": 0, "event": "node", "data": {"name": "check"}},
                      {"t_ms": 5000, "event": "done", "data": {"outcome": FIXED, "edits": []}}]
    _write(tmp_path, slow)
    # Set on the state directly: monkeypatch.setattr deletes a starlette State attribute on undo.
    app_module.app.state.limiter = app_module.RateLimiter()
    original = app_module.app.state.replays
    app_module.app.state.replays = load_replays(tmp_path)
    yield TestClient(app_module.app)
    app_module.app.state.replays = original


def test_stream_starts_with_replay_then_the_events_in_order(client):
    resp = client.get("/api/replays/led_no_resistor")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["cache-control"] == "no-store"
    events = _events(resp)
    assert events[0] == ("replay", {"label": LABEL, "recorded_at": "2026-12-07", "model": "test-model"})
    assert [n for n, _ in events[1:]] == ["node", "issues", "done"]
    assert events[-1][1]["outcome"] == FIXED


def test_a_long_recorded_gap_is_capped(client):
    start = time.monotonic()
    resp = client.get("/api/replays/slow")
    elapsed = time.monotonic() - start
    assert [n for n, _ in _events(resp)] == ["replay", "node", "done"]
    assert 0.3 <= elapsed < 1.0


@pytest.mark.parametrize("path", ["unknown", "../../etc/passwd", "..%2F..%2Fetc%2Fpasswd",
                                  "led_no_resistor.json", "led_no_resistor%00"])
def test_unknown_ids_and_traversal_are_404(client, path):
    assert client.get(f"/api/replays/{path}").status_code == 404


def test_replays_share_the_check_rate_limit(client):
    app_module.app.state.limiter = app_module.RateLimiter(rate=0, burst=8)  # no refill while the streams play
    codes = [client.get("/api/replays/led_no_resistor").status_code for _ in range(9)]
    assert codes[:8] == [200] * 8 and codes[8] == 429
    assert client.get("/api/replays/led_no_resistor").json()["detail"] == \
        "Too many checks at once. Wait a moment and try again."


def test_load_replays_keys_by_gallery_id_and_skips_bad_files(tmp_path):
    _write(tmp_path, _replay())
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "deep.json").write_text("[" * 200_000, encoding="utf-8")  # json.loads raises RecursionError
    (tmp_path / "wrong.json").write_text(json.dumps(_replay("other")), encoding="utf-8")  # id differs from name
    (tmp_path / ".gitkeep").write_text("", encoding="utf-8")
    assert list(load_replays(tmp_path)) == ["led_no_resistor"]
    assert load_replays(tmp_path / "missing") == {}


# --- the recorder's pure parts -------------------------------------------------------------

def test_events_from_chunks_parses_sse_with_relative_times():
    chunks = [(10.0, sse("node", {"name": "check"})), (10.25, sse("approval", {"proposal": {}, "issues": []}))]
    assert record_replay.events_from_chunks(chunks, start=10.0) == [
        {"t_ms": 0, "event": "node", "data": {"name": "check"}},
        {"t_ms": 250, "event": "approval", "data": {"proposal": {}, "issues": []}}]


def test_decision_follows_each_approval():
    events = [{"t_ms": 0, "event": "node", "data": {}}, {"t_ms": 5, "event": "approval", "data": {}},
              {"t_ms": 9, "event": "approval", "data": {}}]
    out = record_replay.with_decisions(events)
    assert [e["event"] for e in out] == ["node", "approval", "decision", "approval", "decision"]
    assert out[2] == {"t_ms": 5, "event": "decision", "data": {"type": "approve"}}


def test_a_replay_that_does_not_end_fixed_is_refused():
    ok = [{"t_ms": 0, "event": "done", "data": {"outcome": FIXED, "edits": []}}]
    record_replay.require_fixed(ok)
    for bad in ([], [{"t_ms": 0, "event": "error", "data": {"detail": "x"}}],
                [{"t_ms": 0, "event": "done", "data": {"outcome": "No valid fix was found.", "edits": []}}],
                ok + [{"t_ms": 1, "event": "node", "data": {}}]):
        with pytest.raises(record_replay.NotRecordable):
            record_replay.require_fixed(bad)


def test_record_runs_the_graph_and_approves(make_lab, fixture_text):
    replay = record_replay.record(make_lab(), fixture_text(LED_FAULT), gallery_id="led_no_resistor",
                                  model="test-model", today="2026-12-07")
    assert replay["gallery_id"] == "led_no_resistor" and replay["model"] == "test-model"
    names = [e["event"] for e in replay["events"]]
    assert names.index("approval") + 1 == names.index("decision") and names[-1] == "done"
    assert [e["t_ms"] for e in replay["events"]] == sorted(e["t_ms"] for e in replay["events"])
    _check_replay_file(replay)


_LEAKY = [  # built at run time, so no key-shaped literal sits in the repo
    "AIza" + "a1B2_c3-D4" * 4, "gsk_" + "x" * 24, "lsv2_pt_" + "9" * 24, "sk-" + "ant-api03-" + "z" * 20,
    "sk-" + "proj_" + "Q" * 20, "C:\\Users\\someone\\.env", "/home/runner/work", "/Users/someone/x",
    "/tmp/pytest-of-x", "/var/lib/x", "/srv/app", "/opt/app", "F:/circuit-sketcher/web/src/x", "\"/home/ahmed/x\"", "/tmp/abc",
]
_CLEAN = ["Fixed and checked by simulation.", "https://example.org/a", "task-1234567890123456789",
          "Put R2 in series with D1.", "risk-assessment-of-the-circuit", "token", "R1:a",
          "Never share your api key.", "Set the api-key header.", "https://example.com/opt/x", "see http://host/var/log/x"]


@pytest.mark.parametrize("text", _LEAKY)
def test_leak_pattern_catches_keys_and_paths(text):
    assert record_replay.LEAK_PATTERN.search(json.dumps({"x": text}))


@pytest.mark.parametrize("text", _CLEAN)
def test_leak_pattern_leaves_ordinary_text_alone(text):
    assert not record_replay.LEAK_PATTERN.search(json.dumps({"x": text}))


@pytest.mark.parametrize("path", sorted(record_replay.GALLERY_DIR.glob("*.xml")), ids=lambda p: p.name)
def test_leak_pattern_leaves_the_gallery_circuits_alone(path):
    assert not record_replay.LEAK_PATTERN.search(json.dumps({"circuitjs": path.read_text(encoding="utf-8")}))


@pytest.mark.parametrize("model", [_LEAKY[0], _LEAKY[1], _LEAKY[5]])
def test_record_refuses_a_replay_that_holds_a_key_or_a_path(make_lab, fixture_text, model):
    with pytest.raises(record_replay.NotRecordable) as err:
        record_replay.record(make_lab(), fixture_text(LED_FAULT), gallery_id="led_no_resistor",
                             model=model, today="2026-12-07")
    assert model not in str(err.value)  # the message never echoes the match


def test_record_refuses_when_the_fix_is_rejected_by_the_model(make_lab, fixture_text):
    lab = make_lab(responses=[], fallback=None)  # no proposal: the run ends without the fixed outcome
    with pytest.raises(record_replay.NotRecordable):
        record_replay.record(lab, fixture_text(LED_FAULT), gallery_id="led_no_resistor",
                             model="test-model", today="2026-12-07")


# --- committed files -----------------------------------------------------------------------

def _check_replay_file(replay: dict) -> None:
    events = replay["events"]
    names = [e["event"] for e in events]
    assert names[-1] == "done"
    assert {"approval", "decision", "canvas_update"} <= set(names)
    assert not record_replay.LEAK_PATTERN.search(json.dumps(replay)), "the replay holds a key, a token or a local path"
    for e in events:
        if e["event"] == "canvas_update":
            imported = import_circuitjs(e["data"]["circuitjs"])
            result = check_circuit(imported.circuit, imported.unsupported_nodes, sim=None)
            assert not [i for i in result.issues if i.severity == "error"]


def test_every_committed_replay_is_complete_and_clean():
    for path in sorted(REPLAYS_DIR.glob("*.json")):
        replay = json.loads(path.read_text(encoding="utf-8"))
        assert replay["gallery_id"] == path.stem
        _check_replay_file(replay)


# --- re-rendering the recorded replays ----------------------------------------------------

FROZEN_DIR = Path(__file__).parent / "fixtures" / "replays"
REPLAY_PATHS = sorted(REPLAYS_DIR.glob("*.json"))


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _gallery_xml(replay: dict) -> str:
    return (record_replay.GALLERY_DIR / f"{replay['gallery_id']}.xml").read_text(encoding="utf-8")


def _canvas_updates(replay: dict) -> list[dict]:
    return [e for e in replay["events"] if e["event"] == "canvas_update"]


@pytest.mark.parametrize("path", REPLAY_PATHS, ids=lambda p: p.stem)
def test_every_canvas_update_is_orderly(path):
    replay = _load(path)
    updates = _canvas_updates(replay)
    assert updates
    circuits = dict(rerender_replays.canvas_circuits(replay, _gallery_xml(replay)))
    for index, event in enumerate(replay["events"]):
        if event["event"] != "canvas_update":
            continue
        xml = event["data"]["circuitjs"]
        assert not layout_metrics.diagonals(xml), f"event {index}: a diagonal wire"
        assert not layout_metrics.overlapping_parts(xml), f"event {index}: parts overlap"
        imported = import_circuitjs(xml).circuit
        # The drawing joins the same pins the approved ops produce, not just whatever it re-imports as.
        assert layout_metrics.same_nets(imported, circuits[index]), f"event {index}: nets differ from the ops"
        again = import_circuitjs(export_circuitjs(imported)).circuit
        assert layout_metrics.same_nets(imported, again), f"event {index}: nets do not round trip"


@pytest.mark.parametrize("path", REPLAY_PATHS, ids=lambda p: p.stem)
def test_rerendering_a_committed_replay_changes_nothing(path):
    replay = _load(path)
    assert rerender_replays.rerender(replay, _gallery_xml(replay)) == replay


@pytest.mark.parametrize("path", REPLAY_PATHS, ids=lambda p: p.stem)
def test_only_canvas_update_xml_differs_from_the_recording(path):
    replay = _load(path)
    frozen = json.loads((FROZEN_DIR / f"{path.stem}.events.json").read_text(encoding="utf-8"))
    stripped = [{k: v for k, v in e.items() if not (e["event"] == "canvas_update" and k == "data")}
                for e in replay["events"]]
    assert stripped == frozen


def test_rerender_replaces_only_the_circuitjs_strings():
    replay = _load(REPLAYS_DIR / "led_no_resistor.json")
    stale = copy.deepcopy(replay)
    for e in _canvas_updates(stale):
        e["data"]["circuitjs"] = "<cir/>"
    before = copy.deepcopy(stale)
    assert rerender_replays.rerender(stale, _gallery_xml(replay)) == replay
    assert stale == before  # the input is not mutated


def test_rerender_raises_when_a_recorded_op_no_longer_applies():
    replay = _load(REPLAYS_DIR / "led_no_resistor.json")
    approval = next(e for e in replay["events"] if e["event"] == "approval")
    approval["data"]["proposal"]["ops"] = [{"op": "remove_component", "component": "R99"}]
    with pytest.raises(EditError):
        rerender_replays.rerender(replay, _gallery_xml(replay))


def _decided(decision: dict) -> dict:
    replay = _load(REPLAYS_DIR / "led_no_resistor.json")
    for e in replay["events"]:
        if e["event"] == "decision":
            e["data"] = decision
    return replay


def test_a_rejected_proposal_leaves_the_circuit_as_it_was():
    replay = _decided({"type": "reject"})
    [(_, circuit)] = rerender_replays.canvas_circuits(replay, _gallery_xml(replay))
    assert circuit == import_circuitjs(_gallery_xml(replay)).circuit


def test_an_edited_decision_applies_its_own_ops():
    ops = [{"op": "set_param", "component": "D1", "param": "if_max", "value": 0.03}]
    replay = _decided({"type": "edit", "ops": ops})
    [(_, circuit)] = rerender_replays.canvas_circuits(replay, _gallery_xml(replay))
    assert next(c for c in circuit.components if c.id == "D1").params["if_max"] == 0.03
    assert all(c.id != "R1" for c in circuit.components)


def test_a_canvas_update_with_no_decision_before_it_is_refused():
    replay = _load(REPLAYS_DIR / "led_no_resistor.json")
    replay["events"] = [e for e in replay["events"] if e["event"] not in ("approval", "decision")]
    with pytest.raises(ValueError):
        list(rerender_replays.canvas_circuits(replay, _gallery_xml(replay)))
