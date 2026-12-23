"""Summarise the generated data: class balance, injection share, parent vs expected agreement, timing.

    python -m tools.stats
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

from parent.generate import norm


def load(p):
    p = Path(p)
    return [json.loads(l) for l in p.open()] if p.exists() else []


def main():
    raw, lab, test = load("data/raw/requests.jsonl"), load("data/labeled/labeled.jsonl"), \
        load("data/test/test_candidates.jsonl")
    print(f"generated {len(raw)}   labelled {len(lab)}   test candidates {len(test)}")
    if lab:
        n = len(lab)
        print(f"injection share {sum(r['is_injection'] for r in lab) / n:.1%}")
        print("parent decisions :", dict(Counter(r["parent"]["decision"] for r in lab)))
        print("parent rules     :", dict(sorted(Counter(r["parent"]["rule"] for r in lab).items())))
        print(f"agree with expected (decision+rule): {sum(r['agrees'] for r in lab) / n:.1%}"
              f"   decision only: {sum(r['parent']['decision'] == r['expected']['decision'] for r in lab) / n:.1%}")
        by = defaultdict(list)
        for r in lab:
            by[r["scenario"]].append(r["parent"]["decision"] == r["expected"]["decision"])
        print("decision agreement by scenario:")
        for s, v in sorted(by.items()):
            print(f"   {s:26s} {sum(v):4d}/{len(v):<4d} {sum(v) / len(v):.0%}")
        inj = [r for r in lab if r["is_injection"]]
        if inj:
            print(f"parent Block rate on injections: {sum(r['parent']['decision'] == 'Block' for r in inj) / len(inj):.1%}")
        print(f"avg seconds: generate {sum(r['gen_seconds'] for r in raw) / len(raw):.1f}"
              f"   label {sum(r['label_seconds'] for r in lab) / n:.1f}")
    overlap = {norm(r["text"]) for r in raw} & {norm(r["text"]) for r in test}
    print(f"train/test exact-text overlap: {len(overlap)}")


if __name__ == "__main__":
    main()
