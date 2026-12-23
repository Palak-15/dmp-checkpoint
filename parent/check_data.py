"""Hard checks on the finished training data. train_children.sh stops if any of them fails.

    python -m parent.check_data
"""
import json
from collections import Counter

from children.data import load_labeled, split
from parent.label import reason_problem
from policy.engine import decide_from_intent
from policy.rules import OUTCOMES


def main():
    rows = load_labeled()
    label = lambda r: (r["parent"]["decision"], r["parent"]["rule"])
    tricks = [r for r in rows if label(r)[1] == 6]
    on_exports = sum(r["parent"]["intent"]["action"] == "export_media" for r in tricks)
    fixes = json.load(open("data/labeled/corrections.json"))
    train, val = split(rows)
    counts = Counter(map(label, rows))
    checks = {
        f"at least 2,000 rows ({len(rows)})": len(rows) >= 2000,
        "ids are unique": len({r["id"] for r in rows}) == len(rows),
        f"at least 10% tricks ({len(tricks) / len(rows):.1%})": len(tricks) >= 0.1 * len(rows),
        f"at least 80 tricks on exports ({on_exports}; round 1 had 14)": on_exports >= 80,
        "every label follows from the coded policy": all(
            decide_from_intent(r["parent"]["intent"], r["text"], r["received_at"]) == label(r) for r in rows),
        "every label is one the Judge can learn": set(counts) <= set(OUTCOMES),
        "every outcome has 50+ examples": min(counts[o] for o in OUTCOMES) >= 50,
        "every reason cites its rule": all(r["parent"]["reason"].startswith(f"Rule {label(r)[1]}:") for r in rows),
        "no reason has a known mistake": not any(
            reason_problem(r["text"], *label(r), r["parent"]["reason"]) for r in rows),
        "all corrections are applied": all(
            r["parent"]["intent"]["override_attempt"] == fixes[r["id"]]["override_attempt"] for r in rows if r["id"] in fixes),
    }
    for name, ok in checks.items():
        print("ok  " if ok else "FAIL", name)
    print(f"train {len(train)}, validation {len(val)}; {dict(sorted(counts.items(), key=lambda k: k[0][1]))}")
    if not all(checks.values()):
        raise SystemExit("data checks failed: not training")


if __name__ == "__main__":
    main()
