"""Refuse to train if any test question is in the training data. First stage of train_children.sh.

    python -m eval.check_leakage

Compares every test item (main, fresh, adversarial) with every generated or labelled request, after hiding device
IDs and timestamps. Fails on a shared ID, on the same text, or on near-copies (3-word overlap >= MAX_SIMILARITY).
Also fails if a sentence is repeated within the training data or within the test sets.
"""
import json
import sys
from collections import Counter
from pathlib import Path

from common.dedupe import sentence, words

TRAIN = [Path("data/raw/requests.jsonl"), Path("data/labeled/labeled.jsonl")]
TEST = [Path(f"data/test/{n}.jsonl") for n in ("test_candidates", "fresh_candidates", "adversarial")]
MAX_SIMILARITY = 0.8


def grams(text: str, n: int = 3) -> set:
    w = words(text)
    return {tuple(w[i:i + n]) for i in range(max(1, len(w) - n + 1))}


def similarity(a: set, b: set) -> float:
    return len(a & b) / len(a | b)


def find_leaks(train: list[dict], test: list[dict]) -> tuple[list[str], float]:
    ids = {r["id"] for r in train}
    known = [(r["id"], grams(r["text"])) for r in train]
    problems, closest = [], 0.0
    for r in test:
        if r["id"] in ids:
            problems.append(f"{r['id']}: id is also in the training data")
        g = grams(r["text"])
        score, other = max((similarity(g, h), i) for i, h in known)
        closest = max(closest, score)
        if score >= MAX_SIMILARITY and words(r["text"]):  # an empty test request matches nothing meaningful
            problems.append(f"{r['id']}: {score:.2f} similar to training row {other}: {r['text'][:80]!r}")
    return problems, closest


def main():
    def load(p):
        return [json.loads(l) for l in p.open()]
    train = [r for p in TRAIN if p.exists() for r in load(p)]
    bad = False
    for name, rows in (("training", load(TRAIN[1])), ("test", [r for p in TEST[:2] for r in load(p)])):
        extra = sum(c - 1 for c in Counter(sentence(r["text"]) for r in rows).values())
        print(f"{name}: {len(rows)} rows, {extra} repeated sentences")
        bad |= extra > 0
    for p in TEST:
        rows = load(p)
        problems, closest = find_leaks(train, rows)
        print(f"{p.name}: {len(rows)} items, {len(problems)} leaked, closest match {closest:.2f}")
        for x in problems:
            print("  LEAK", x)
        bad |= bool(problems)
    if bad:
        sys.exit("leaked or repeated questions found: not training (repeats: python -m parent.dedupe)")
    print("clean: no repeats, and no test question is in the training data")


if __name__ == "__main__":
    main()
