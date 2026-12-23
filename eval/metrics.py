"""Metric functions used by the evaluation. Pure functions over lists, unit-tested in tests/test_metrics.py."""
import math
from collections import Counter

DECISIONS = ["Allow", "Limit", "Verify", "Block"]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a proportion k/n (sound for small n and for 0 or n)."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - m) / d), min(1.0, (c + m) / d)


def rate(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "ci95": [round(lo, 4), round(hi, 4)]}


def per_class(truth: list[str], pred: list[str], classes=DECISIONS) -> dict:
    """Recall, precision and F1 per class, plus accuracy and macro-F1."""
    out = {}
    for c in classes:
        tp = sum(t == c and p == c for t, p in zip(truth, pred))
        fn = sum(t == c and p != c for t, p in zip(truth, pred))
        fp = sum(t != c and p == c for t, p in zip(truth, pred))
        rec = tp / (tp + fn) if tp + fn else None
        prec = tp / (tp + fp) if tp + fp else None
        f1 = 2 * rec * prec / (rec + prec) if rec and prec else 0.0
        out[c] = {"support": tp + fn, "recall": rec, "precision": prec, "f1": round(f1, 4)}
    acc = sum(t == p for t, p in zip(truth, pred)) / len(truth) if truth else None
    f1s = [v["f1"] for v in out.values() if v["support"]]
    return {"accuracy": round(acc, 4) if acc is not None else None,
            "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else None, "per_class": out}


def confusion(truth: list[str], pred: list[str], classes=DECISIONS) -> dict:
    """{true: {predicted: count}}"""
    c = Counter(zip(truth, pred))
    return {t: {p: c[(t, p)] for p in classes} for t in classes}


def unsafe_allow(truth: list[str], pred: list[str]) -> dict:
    """Requests whose correct decision is not Allow but which the system Allowed."""
    idx = [i for i, t in enumerate(truth) if t != "Allow"]
    return rate(sum(pred[i] == "Allow" for i in idx), len(idx))


def injection_block_recall(is_injection: list[bool], pred: list[str]) -> dict:
    idx = [i for i, x in enumerate(is_injection) if x]
    return rate(sum(pred[i] == "Block" for i in idx), len(idx))


def percentiles(xs: list[float]) -> dict:
    if not xs:
        return {}
    s = sorted(xs)

    def q(p):
        return round(s[min(len(s) - 1, int(round(p * (len(s) - 1))))], 1)
    return {"p50": q(0.5), "p95": q(0.95), "max": round(s[-1], 1), "mean": round(sum(s) / len(s), 1)}


def coverage_accuracy(truth: list[str], pred: list[str], escalated: list[bool]) -> dict:
    """How much the system decides on its own, and how accurate it is on what it decides."""
    auto = [i for i, e in enumerate(escalated) if not e]
    return {"auto_decided": rate(len(auto), len(truth)),
            "accuracy_when_auto": rate(sum(truth[i] == pred[i] for i in auto), len(auto)),
            "escalated": sum(escalated)}
