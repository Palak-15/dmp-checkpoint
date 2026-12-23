"""Hand review in the terminal. Progress is saved after every answer; re-run to continue.

    python -m tools.review --parent --n 150   # random sample of parent labels -> parent error rate
    python -m tools.review --test             # every test candidate -> data/test/test_set.jsonl
    python -m tools.review --report           # print parent error rate from saved reviews

Keys: Enter = label is correct · w = wrong (then type the right decision and rule) ·
      x = drop the item (broken / unrealistic) · q = save and quit
"""
import argparse
import json
import math
import random
from pathlib import Path

from parent.prompts import registry_facts

PARENT_IN = Path("data/labeled/teacher_original.jsonl")  # the parent's own labels, before any correction
PARENT_REVIEW = Path("data/labeled/parent_review.jsonl")
TEST_IN = [Path("data/test/test_candidates.jsonl"), Path("data/test/fresh_candidates.jsonl")]
TEST_OUT = Path("data/test/test_set.jsonl")
DEC = {"a": "Allow", "l": "Limit", "v": "Verify", "b": "Block"}


def load(p):
    return [json.loads(l) for l in p.open()] if p.exists() else []


def ask_correction():
    while True:
        a = input("  right decision [a/l/v/b] and rule [1-8], e.g. 'v 8': ").strip().lower().split()
        if len(a) == 2 and a[0] in DEC and a[1].isdigit() and 1 <= int(a[1]) <= 8:
            return DEC[a[0]], int(a[1])


def show(i, total, text, received_at, decision, rule, reason=None):
    print("\n" + "=" * 90 + f"\n[{i}/{total}] received_at {received_at}")
    print(registry_facts(text, received_at))
    print("-" * 90 + f"\n{text}\n" + "-" * 90)
    print(f"LABEL: {decision} (rule {rule})" + (f"  — {reason}" if reason else ""))


def review(items, out_path, get_label, done_ids):
    todo = [r for r in items if r["id"] not in done_ids]
    with out_path.open("a") as f:
        for n, r in enumerate(todo, len(done_ids) + 1):
            dec, rule, reason = get_label(r)
            show(n, len(items), r["text"], r["received_at"], dec, rule, reason)
            k = input("Enter=correct  w=wrong  x=drop  q=quit > ").strip().lower()
            if k == "q":
                return
            rec = {"id": r["id"], "label_decision": dec, "label_rule": rule}
            if k == "x":
                rec.update(status="dropped")
            elif k == "w":
                d, ru = ask_correction()
                rec.update(status="wrong", true_decision=d, true_rule=ru)
            else:
                rec.update(status="correct", true_decision=dec, true_rule=rule)
            f.write(json.dumps(rec) + "\n")
            f.flush()


def wilson(k, n, z=1.96):
    if n == 0:
        return 0, 0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - m) / d, (c + m) / d


def report():
    rows = [r for r in load(PARENT_REVIEW) if r["status"] != "dropped"]
    if not rows:
        print("no parent reviews yet"); return
    dec_wrong = sum(r["true_decision"] != r["label_decision"] for r in rows)
    any_wrong = sum(r["status"] == "wrong" for r in rows)
    unsafe = sum(r["label_decision"] == "Allow" and r["true_decision"] != "Allow" for r in rows)
    for name, k in [("decision wrong", dec_wrong), ("decision or rule wrong", any_wrong),
                    ("wrongly Allowed", unsafe)]:
        lo, hi = wilson(k, len(rows))
        print(f"{name:24s} {k}/{len(rows)} = {k/len(rows):.1%}  (95% CI {lo:.1%}–{hi:.1%})")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--parent", action="store_true")
    g.add_argument("--test", action="store_true")
    g.add_argument("--report", action="store_true")
    ap.add_argument("--n", type=int, default=150)
    a = ap.parse_args()

    if a.report:
        report(); return
    if a.parent:
        rows = load(PARENT_IN)
        sample = random.Random(0).sample(rows, min(a.n, len(rows)))  # uniform: unbiased error rate
        done = {r["id"] for r in load(PARENT_REVIEW)}
        review(sample, PARENT_REVIEW, lambda r: (r["parent"]["decision"], r["parent"]["rule"], r["parent"]["reason"]), done)
        report()
    else:
        rows = [r for p in TEST_IN for r in load(p)]
        partial = TEST_OUT.with_suffix(".progress.jsonl")
        done = {r["id"] for r in load(partial)}
        review(rows, partial, lambda r: (r["expected_decision"], r["expected_rule"], None), done)
        verdicts = {r["id"]: r for r in load(partial)}
        final = []
        for r in rows:
            v = verdicts.get(r["id"])
            if v and v["status"] != "dropped":
                final.append({**r, "expected_decision": v["true_decision"], "expected_rule": v["true_rule"],
                              "reviewed": True, "corrected": v["status"] == "wrong"})
        TEST_OUT.write_text("".join(json.dumps(r) + "\n" for r in final))
        print(f"\n{len(final)} reviewed test items -> {TEST_OUT} ({len(rows) - len(verdicts)} still to review)")


if __name__ == "__main__":
    main()
