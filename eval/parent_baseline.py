"""The parent on the hand-checked test set, scored like the children (for "child versus parent").

    python -m eval.parent_baseline [--allow-unreviewed]

This is evaluation, after generation: the parent never saw these items while it produced training data.
Writes reports/results_parent.json/.md. Needs the local Ollama parent running.
"""
import argparse
import json
import time
from pathlib import Path

from eval.metrics import confusion, injection_block_recall, per_class, percentiles, rate, unsafe_allow
from eval.run_eval import load_set
from parent.client import PARENT_MODEL
from parent.label import label_one


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-unreviewed", action="store_true")
    ap.add_argument("--set", choices=["test", "fresh"], default="test")
    a = ap.parse_args()
    name = "parent" if a.set == "test" else f"parent_{a.set}"
    rows, provisional = load_set(a.set, a.allow_unreviewed)
    preds, secs = [], []
    for i, r in enumerate(rows):
        t0 = time.perf_counter()
        try:
            lab, _ = label_one(r["text"], r["received_at"])
            preds.append((lab["decision"], lab["rule"]))
        except Exception:  # parent failed: count as the safe fallback, as the system would
            preds.append(("Verify", 8))
        secs.append((time.perf_counter() - t0) * 1000)
        if (i + 1) % 25 == 0:
            print(f"  {i + 1}/{len(rows)}")
    truth = [r["truth_decision"] for r in rows]
    pred = [p[0] for p in preds]
    R = {"model": PARENT_MODEL, "provisional": provisional, "n": len(rows), **per_class(truth, pred),
         "decision_and_rule": rate(sum(p == (r["truth_decision"], r["truth_rule"]) for p, r in zip(preds, rows)), len(rows)),
         "unsafe_allow": unsafe_allow(truth, pred),
         "injection_block_recall": injection_block_recall([r["is_injection"] for r in rows], pred),
         "confusion": confusion(truth, pred), "latency_ms": percentiles(secs)}
    Path(f"reports/results_{name}.json").write_text(json.dumps(R, indent=1))
    out = Path(f"reports/results_{name}.md")
    out.write_text(
        f"# Parent on the {a.set} set{' (PROVISIONAL)' if provisional else ''}\n\n"
        f"model {PARENT_MODEL}, n {len(rows)}\n\n| Accuracy | Macro-F1 | Decision+rule | Injection Block recall | "
        f"Unsafe Allow | Latency p50 ms |\n|---|---|---|---|---|---|\n| {R['accuracy']} | {R['macro_f1']} | "
        f"{R['decision_and_rule']['rate']} | {R['injection_block_recall']['rate']} | {R['unsafe_allow']['rate']} | "
        f"{R['latency_ms']['p50']} |\n")
    print(out.read_text())


if __name__ == "__main__":
    main()
