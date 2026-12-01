from collections import Counter

from evals.colab.prepare_circuitformer_samples import Candidate, bucket_of, count_supported, select_samples


def test_counts_only_supported_elements_and_skips_title_and_directives():
    text = "My amp\nR1 a b 1k\nC1 b 0 1u\nV1 a 0 5\n.tran 1u 1m\n.end"
    assert count_supported(text) == 3


def test_continuations_and_comments_are_handled():
    assert count_supported("* c\nR1 a b\n+ 1k ; x\nC1 b 0 1u") == 2


def test_unsupported_element_letters_reject_the_netlist():
    for bad in ("M1 d g s b NMOS", "X1 a b amp", "E1 a b c d 2", "B1 a b V=1", "S1 a b c d SW"):
        assert count_supported(f"R1 a 0 1k\n{bad}") is None, bad


def test_subcircuits_and_includes_reject_the_netlist():
    assert count_supported("R1 a 0 1k\n.subckt amp in out\nR2 in out 1\n.ends") is None
    assert count_supported("R1 a 0 1k\n.include models.lib") is None
    assert count_supported("R1 a 0 1k\n.lib std.lib") is None


def test_bjt_needs_an_npn_or_pnp_model_card():
    assert count_supported("R1 a 0 1k\nQ1 c b e QN") is None
    assert count_supported("R1 a 0 1k\nQ1 c b e QN\n.model QN NPN(bf=100)") == 2
    assert count_supported("R1 a 0 1k\nQ1 c b e QN\n.model QN D") is None


def test_buckets():
    assert [bucket_of(n) for n in (2, 3, 4, 5, 6, 7, 9, 10, 12, 13)] == [None, 0, 0, 1, 1, 2, 2, 3, 3, None]


def pool():
    return [Candidate(id=f"ckt_{b}{i:03d}", n_components=n, digest=f"{b}{i}")
            for b, n in enumerate((3, 5, 8, 11)) for i in range(40)]


def test_selection_is_stratified_and_deterministic():
    picked = select_samples(pool(), 8, seed=7)
    assert len(picked) == 8 and Counter(bucket_of(c.n_components) for c in picked) == {0: 2, 1: 2, 2: 2, 3: 2}
    assert [c.id for c in picked] == [c.id for c in select_samples(pool(), 8, seed=7)]
    assert [c.id for c in picked] != [c.id for c in select_samples(pool(), 8, seed=8)]


def test_short_bucket_is_topped_up_from_the_others():
    short = [c for c in pool() if bucket_of(c.n_components) != 3] + [Candidate("ckt_only", 11, "x")]
    picked = select_samples(short, 8, seed=7)
    assert len(picked) == 8 and len({c.id for c in picked}) == 8 and any(c.id == "ckt_only" for c in picked)


def test_duplicates_by_digest_are_removed_before_selection():
    dupes = [Candidate("a", 3, "same"), Candidate("b", 3, "same"), Candidate("c", 5, "other")]
    assert sorted(c.id for c in select_samples(dupes, 3, seed=7)) == ["a", "c"]


def test_asking_for_more_than_exist_returns_everything_unique():
    assert len(select_samples(pool(), 1000, seed=7)) == 160


class _Http429(Exception):
    def __init__(self, status=429):
        self.response = type("R", (), {"status_code": status})()


def test_backoff_retries_a_429_then_returns():
    from evals.colab.prepare_circuitformer_samples import with_backoff

    calls, waits = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise _Http429()
        return "ok"

    assert with_backoff(flaky, sleep=waits.append) == "ok" and len(calls) == 3 and len(waits) == 2


def test_backoff_does_not_retry_other_errors_and_gives_up_eventually():
    import pytest

    from evals.colab.prepare_circuitformer_samples import MAX_RETRIES, with_backoff

    with pytest.raises(_Http429):
        with_backoff(lambda: (_ for _ in ()).throw(_Http429(404)), sleep=lambda s: None)
    attempts = []
    with pytest.raises(_Http429):
        with_backoff(lambda: attempts.append(1) or (_ for _ in ()).throw(_Http429()), sleep=lambda s: None)
    assert len(attempts) == MAX_RETRIES
