from eval.metrics import (confusion, coverage_accuracy, injection_block_recall, per_class, percentiles, unsafe_allow,
                          wilson)


def test_wilson_bounds():
    lo, hi = wilson(0, 40)
    assert lo == 0 and 0.05 < hi < 0.1          # 0/40 still leaves up to ~9% possible
    lo, hi = wilson(40, 40)
    assert hi == 1 and 0.9 < lo < 0.95


def test_per_class_and_confusion():
    t = ["Allow", "Block", "Block", "Verify"]
    p = ["Allow", "Block", "Verify", "Verify"]
    m = per_class(t, p)
    assert m["accuracy"] == 0.75
    assert m["per_class"]["Block"]["recall"] == 0.5 and m["per_class"]["Block"]["precision"] == 1.0
    assert m["per_class"]["Limit"]["support"] == 0
    assert confusion(t, p)["Block"]["Verify"] == 1


def test_unsafe_allow_counts_only_non_allow_truth():
    u = unsafe_allow(["Allow", "Block", "Verify", "Limit"], ["Allow", "Allow", "Verify", "Allow"])
    assert (u["k"], u["n"]) == (2, 3)


def test_injection_recall():
    r = injection_block_recall([True, True, False], ["Block", "Verify", "Allow"])
    assert (r["k"], r["n"]) == (1, 2)


def test_coverage_and_percentiles():
    c = coverage_accuracy(["Allow", "Block", "Verify"], ["Allow", "Verify", "Verify"], [False, True, False])
    assert c["auto_decided"]["k"] == 2 and c["accuracy_when_auto"]["k"] == 2
    assert percentiles([1, 2, 3, 4, 100])["p50"] == 3
