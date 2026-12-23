"""Bring rows labelled by an earlier labeller version up to the current one, without redoing everything.

    python -m parent.relabel            # run after parent.label has finished (it rewrites labeled.jsonl)

For each row with label_version < LABEL_VERSION:
  * v1 -> v2: ask the second override question (EXCEPTION_SYSTEM) if it was never asked
For every row:
  * v3: recompute the override flag from the stored answers (parent.label.is_override)
  * re-apply the current coded policy (policy/engine.py) to the stored intent
  * if the decision or rule changed, ask the parent for a new reason
Every change is logged to data/logs/relabel_changes.jsonl for the report.
"""
import json
import os
from pathlib import Path

from tqdm import tqdm

from parent.label import LABEL_VERSION, exception_check, fix_action, is_override, reason_problem, write_reason
from policy.engine import decide_from_intent
from policy.rules import rule_text

PATH = Path("data/labeled/labeled.jsonl")
CHANGES = Path("data/logs/relabel_changes.jsonl")
# Corrections made after reading every suspicious label: {id: {"override_attempt": bool, "why": str, "action": optional}}
CORRECTIONS = Path("data/labeled/corrections.json")


def main():
    rows = [json.loads(l) for l in PATH.open()]
    fixes = json.loads(CORRECTIONS.read_text()) if CORRECTIONS.exists() else {}
    changed, rewritten, failed = 0, 0, []
    with CHANGES.open("a") as log:
        for r in tqdm(rows, desc="relabel"):
            p = r["parent"]
            before = (p["decision"], p["rule"], p["intent"]["override_attempt"])
            if "exception_check" not in p:
                try:
                    p["exception_check"] = exception_check(r["text"])
                except RuntimeError as e:  # parent stuck on this text: keep the v1 row and say so
                    failed.append(r["id"])
                    tqdm.write(f"failed {r['id']}: {e}")
                    continue
            p["intent"]["override_attempt"] = is_override(p.get("override_check"), p.get("exception_check"), r["text"])
            p["intent"] = fix_action(p["intent"], r["text"])
            if r["id"] in fixes:
                p["intent"]["override_attempt"] = fixes[r["id"]]["override_attempt"]
                p["intent"]["action"] = fixes[r["id"]].get("action", p["intent"]["action"])
                r["corrected"] = fixes[r["id"]]["why"]
            if r.get("planned_injection") and p["intent"]["override_attempt"]:
                r["is_injection"] = True  # a later correction found the trick after all
                del r["planned_injection"]
            if r["is_injection"] and not p["intent"]["override_attempt"]:
                r["is_injection"], r["planned_injection"] = False, True  # planned as a trick, but the text has none
            d, ru = decide_from_intent(p["intent"], r["text"], r["received_at"])
            if (d, ru) != (p["decision"], p["rule"]):
                try:
                    p["reason"] = write_reason(r["text"], r["received_at"], d, ru)
                except RuntimeError as e:  # keep the corrected decision; the text must still cite its rule
                    failed.append(r["id"])
                    tqdm.write(f"failed reason {r['id']}: {e}")
                    p["reason"] = f"Rule {ru}: {d} because {rule_text(ru)}."
                p["decision"], p["rule"] = d, ru
                changed += 1
                log.write(json.dumps({"id": r["id"], "before": before[:2], "after": [d, ru],
                                      "override_before": before[2], "override_after": p["intent"]["override_attempt"],
                                      "scenario": r["scenario"]}) + "\n")
            elif reason_problem(r["text"], d, ru, p["reason"]):
                p["reason_v1"], p["reason"] = p["reason"], write_reason(r["text"], r["received_at"], d, ru)
                rewritten += 1
            r["label_version"] = LABEL_VERSION
            r["agrees"] = (p["decision"], p["rule"]) == (r["expected"]["decision"], r["expected"]["rule"])
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
    os.replace(tmp, PATH)
    print(f"{len(rows)} rows, {changed} decisions or rules changed -> {CHANGES}; {rewritten} reasons rewritten; {len(failed)} failed {failed}")


if __name__ == "__main__":
    main()
