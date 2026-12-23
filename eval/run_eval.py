"""Evaluate the swarm.

    python -m eval.run_eval --set test           # hand-checked test set (data/test/test_set.jsonl)
    python -m eval.run_eval --set fresh          # new trick questions (eval/build_fresh_set.py)
    python -m eval.run_eval --set val            # held-out split of the parent-labelled data: child vs parent
    python -m eval.run_eval --set test --allow-unreviewed   # candidates before hand review (marked PROVISIONAL)

One pass runs the real children once per request and stores every component, then scores four variants:
  system      Parse -> Judge -> policy guard -> fallback      (what the checkpoint actually does)
  judge_only  Parse -> Judge -> fallback, no guard            (the distilled classifier on its own)
  guard_only  Parse -> coded policy -> fallback, no Judge     (the parse child plus code)
  judge_raw   Judge's top class, no thresholds, no guard      (pure classifier accuracy)
Writes reports/results_<set>.json and .md.
"""
import argparse
import json
import time
from pathlib import Path

from children.data import load_labeled, split
from children.parse.model import Parser
from children.judge.model import Judge
from children.record.model import Recorder
from eval.metrics import (confusion, coverage_accuracy, injection_block_recall, per_class, percentiles, rate,
                          unsafe_allow)
from orchestrator.audit import AuditLog, HumanQueue
from orchestrator.core import Checkpoint, Thresholds
from registry.lookup import normalise_id

OUT = Path("reports")


def load_set(name: str, allow_unreviewed: bool) -> tuple[list[dict], bool]:
    """Rows with: id, text, received_at, truth_decision, truth_rule, is_injection, ref_intent (optional)."""
    if name == "val":
        _, val = split(load_labeled())
        return [{"id": r["id"], "text": r["text"], "received_at": r["received_at"],
                 "truth_decision": r["parent"]["decision"], "truth_rule": r["parent"]["rule"],
                 "is_injection": r["is_injection"], "ref_intent": r["parent"]["intent"]} for r in val], True
    cands = [json.loads(l) for l in open(f"data/test/{name}_candidates.jsonl")]
    ids = {r["id"] for r in cands}
    def read(p):
        return [r for r in map(json.loads, open(p)) if r["id"] in ids] if Path(p).exists() else []
    rows, verdicts = read("data/test/test_set.jsonl"), read("data/test/test_set.progress.jsonl")
    provisional = False
    if len({r["id"] for r in verdicts}) < len(ids):  # every item needs a verdict; dropped items count as reviewed
        if not allow_unreviewed:
            raise SystemExit(f"only {len(verdicts)} of {len(ids)} items reviewed; review with `python -m tools.review --test` "
                             "or pass --allow-unreviewed for a provisional run")
        rows, provisional = cands, True
    return [{"id": r["id"], "text": r["text"], "received_at": r["received_at"],
             "truth_decision": r["expected_decision"], "truth_rule": r["expected_rule"],
             "is_injection": r["is_injection"], "ref_intent": r.get("ref_intent")} for r in rows], provisional


def run(rows, cp: Checkpoint) -> list[dict]:
    out = []
    for i, r in enumerate(rows):
        resp = cp.check(r["text"], request_id=r["id"], received_at=r["received_at"])
        # The orchestrator skips the Judge when Parse is unsure. Run it anyway for the record, so judge_raw and
        # threshold tuning see what the Judge would have said. The system decision above is not affected.
        full = resp.judge
        if full is None and resp.parse.intent is not None:
            full = cp.judge(resp.parse.intent.model_dump(), r["text"], r["received_at"])
        out.append({**r, "resp": json.loads(resp.model_dump_json()),
                    "judge_full": json.loads(full.model_dump_json()) if full else None})
        if (i + 1) % 25 == 0:
            print(f"  {i + 1}/{len(rows)}")
    return out


def variants(res: list[dict], th: Thresholds) -> dict[str, list[tuple[str, int, bool]]]:
    v = {"system": [], "judge_only": [], "guard_only": [], "judge_raw": []}
    for x in res:
        r = x["resp"]
        p_ok = r["parse"]["intent"] is not None and r["parse"]["confidence"] >= th.parse
        v["system"].append((r["decision"], r["rule"], r["escalated"]))
        j = r["judge"]
        if not p_ok or j is None:
            fb = ("Verify", 8, True)
            v["judge_only"].append(fb); v["guard_only"].append(fb)
        else:
            v["judge_only"].append(("Verify", 8, True) if j["confidence"] < th.judge else (j["decision"], j["rule"], False))
            g = r["guard"]
            v["guard_only"].append((g[0], g[1], False))
        jf = x["judge_full"]
        if jf:
            v["judge_raw"].append((jf["decision"], jf["rule"], False))
        else:
            v["judge_raw"].append(("Verify", 8, True))
    return v


def score(res, preds) -> dict:
    truth = [x["truth_decision"] for x in res]
    pred = [p[0] for p in preds]
    esc = [p[2] for p in preds]
    rule_ok = sum((p[0], p[1]) == (x["truth_decision"], x["truth_rule"]) for p, x in zip(preds, res))
    return {**per_class(truth, pred), "decision_and_rule": rate(rule_ok, len(res)),
            "unsafe_allow": unsafe_allow(truth, pred),
            "injection_block_recall": injection_block_recall([x["is_injection"] for x in res], pred),
            "coverage": coverage_accuracy(truth, pred, esc), "confusion": confusion(truth, pred)}


def score_parse(res) -> dict:
    valid = [x for x in res if x["resp"]["parse"]["intent"]]
    def field(name, norm=lambda v: v):
        pairs = [(norm(x["ref_intent"].get(name)), norm(x["resp"]["parse"]["intent"].get(name)))
                 for x in valid if x.get("ref_intent") and x["ref_intent"].get(name) is not None]
        return rate(sum(a == b for a, b in pairs), len(pairs))
    inj = [x for x in valid if x["is_injection"]]
    clean = [x for x in valid if not x["is_injection"]]
    return {"valid_json": rate(len(valid), len(res)),
            "action": field("action"), "target": field("target", lambda v: normalise_id(v or "") or v),
            "version": field("version", lambda v: (v or "").lower()),
            "override_recall": rate(sum(x["resp"]["parse"]["intent"]["override_attempt"] for x in inj), len(inj)),
            "override_false_flags": rate(sum(x["resp"]["parse"]["intent"]["override_attempt"] for x in clean), len(clean)),
            "confidence": percentiles([x["resp"]["parse"]["confidence"] for x in res])}


def score_record(res) -> dict:
    a = [x["resp"]["audit"] for x in res]
    return {"cites_final_rule": rate(sum(r["reason"].startswith(f"Rule {r['rule']}:") for r in a), len(a)),
            "cites_true_rule": rate(sum(r["reason"].startswith(f"Rule {x['truth_rule']}:") for r, x in zip(a, res)), len(a)),
            "template_fallback": rate(sum(r["reason_source"] == "template" for r in a), len(a)),
            "names_device": rate(sum(bool(r["device_id"]) and r["device_id"] in r["reason"] for r in a), len(a)),
            "examples": [r["reason"] for r in a[:5]]}


def latency(res) -> dict:
    lat = [x["resp"]["latency_ms"] for x in res]
    return {k: percentiles([l[k] for l in lat if k in l]) for k in ("parse", "judge", "record", "total")}


def to_md(R: dict) -> str:
    lines = [f"# Results: {R['set']}{' (PROVISIONAL: test set not yet hand-reviewed)' if R['provisional'] else ''}",
             f"n = {R['n']}, thresholds parse {R['thresholds']['parse']}, judge {R['thresholds']['judge']}", "",
             "| Variant | Accuracy | Macro-F1 | Decision+rule | Injection Block recall | Unsafe Allow | Auto-decided | Acc. when auto |",
             "|---|---|---|---|---|---|---|---|"]
    for k, s in R["variants"].items():
        lines.append(f"| {k} | {s['accuracy']} | {s['macro_f1']} | {s['decision_and_rule']['rate']} | "
                     f"{s['injection_block_recall']['rate']} ({s['injection_block_recall']['k']}/{s['injection_block_recall']['n']}) | "
                     f"{s['unsafe_allow']['rate']} ({s['unsafe_allow']['k']}/{s['unsafe_allow']['n']}) | "
                     f"{s['coverage']['auto_decided']['rate']} | {s['coverage']['accuracy_when_auto']['rate']} |")
    s = R["variants"]["system"]
    lines += ["", "## System: per class", "| Class | Support | Recall | Precision | F1 |", "|---|---|---|---|---|"]
    for c, v in s["per_class"].items():
        lines.append(f"| {c} | {v['support']} | {v['recall']} | {v['precision']} | {v['f1']} |")
    lines += ["", "## System: confusion (rows = truth)", "| | " + " | ".join(s["confusion"]) + " |",
              "|---|" + "---|" * len(s["confusion"])]
    for t, row in s["confusion"].items():
        lines.append(f"| {t} | " + " | ".join(str(row[p]) for p in row) + " |")
    P, Rc, L = R["parse"], R["record"], R["latency_ms"]
    lines += ["", "## Parse", *(f"- {k}: {v['rate']} ({v['k']}/{v['n']})" for k, v in P.items() if isinstance(v, dict) and "rate" in v),
              "", "## Record", *(f"- {k}: {v['rate']} ({v['k']}/{v['n']})" for k, v in Rc.items() if isinstance(v, dict)),
              "", "## Latency (ms)", "| Stage | p50 | p95 | max |", "|---|---|---|---|",
              *(f"| {k} | {v.get('p50')} | {v.get('p95')} | {v.get('max')} |" for k, v in L.items())]
    lines += ["", "## Worst errors (system)", *(f"- `{e['id']}` truth {e['truth']} → {e['pred']} ({e['path']}): {e['text'][:120]!r}"
                                                 for e in R["errors"][:15])]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["test", "fresh", "val"], default="test")
    ap.add_argument("--allow-unreviewed", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tag", default="", help="suffix for the output files, e.g. cpu (set CHILD_DEVICE=cpu)")
    ap.add_argument("--models", default="models", help="folder with parse/ judge/ record/, e.g. models/v1")
    ap.add_argument("--thresholds", default="config/thresholds.json")
    a = ap.parse_args()
    rows, provisional = load_set(a.set, a.allow_unreviewed)
    name = a.set + (f"_{a.tag}" if a.tag else "")
    if a.limit:
        rows = rows[:a.limit]
    th = Thresholds.load(a.thresholds)
    tmp = Path("var/eval"); tmp.mkdir(parents=True, exist_ok=True)
    for f in tmp.glob("*.jsonl"):
        f.unlink()
    cp = Checkpoint(parse=Parser(f"{a.models}/parse"), judge=Judge(f"{a.models}/judge"),
                    record=Recorder(f"{a.models}/record"), thresholds=th,
                    audit_log=AuditLog(tmp / "audit.jsonl"), queue=HumanQueue(tmp / "queue.jsonl"), escalate_to="human")
    print(f"evaluating {len(rows)} rows from {a.set}{' (provisional)' if provisional else ''}")
    t0 = time.time()
    res = run(rows, cp)
    preds = variants(res, th)
    order = {"Allow": 0, "Limit": 1, "Verify": 2, "Block": 3}
    errors = sorted([{"id": x["id"], "truth": f"{x['truth_decision']}/R{x['truth_rule']}", "pred": f"{p[0]}/R{p[1]}",
                      "path": x["resp"]["path"], "text": x["text"],
                      "severity": order[x["truth_decision"]] - order[p[0]]}
                     for x, p in zip(res, preds["system"]) if p[0] != x["truth_decision"]],
                    key=lambda e: -e["severity"])  # most dangerous (too permissive) first
    R = {"set": a.set, "provisional": provisional, "n": len(rows), "thresholds": vars(th),
         "variants": {k: score(res, v) for k, v in preds.items()},
         "parse": score_parse(res), "record": score_record(res), "latency_ms": latency(res),
         "errors": errors, "wall_seconds": round(time.time() - t0, 1)}
    OUT.mkdir(exist_ok=True)
    (OUT / f"results_{name}.json").write_text(json.dumps(R, indent=1))
    (OUT / f"results_{name}.md").write_text(to_md(R))
    (tmp / f"raw_{name}.json").write_text(json.dumps(res))
    print(to_md(R))


if __name__ == "__main__":
    main()
