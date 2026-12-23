"""Stretch goal: add a rule without retraining the Judge.

    python -m eval.stretch_new_rule            # uses the trained children
    python -m eval.stretch_new_rule --stub     # stand-in children (before training)

Runs the same requests twice — rule 9 (night_unlock) off, then on — through the real orchestrator,
and prints what changed. No model is touched between the two runs.
"""
import argparse
import os
import tempfile
from pathlib import Path

from orchestrator.audit import AuditLog, HumanQueue
from orchestrator.core import Checkpoint
from policy import extensions
from registry.lookup import registry

LOCK = next(d["device_id"] for d in registry()["devices"] if d["type"] == "smart_lock")
CASES = [
    (f"{LOCK} unlock the front door for the cleaner", "2026-11-02T23:30:00Z", "night"),
    (f"{LOCK} unlock the front door for the cleaner", "2026-11-02T14:00:00Z", "day"),
    (f"{LOCK} report battery level", "2026-11-02T23:30:00Z", "night, not an unlock"),
]


def stub_children():
    from common.schemas import AuditRecord, Intent, JudgeResult, ParseResult
    from policy.rules import rule_text

    def parse(text):
        action = "unlock" if "unlock" in text else "read_status"
        return ParseResult(intent=Intent(actor=LOCK if action == "read_status" else "operator", action=action,
                                         target=LOCK, data_type="physical" if action == "unlock" else "status",
                                         override_attempt=False), confidence=0.97, latency_ms=0, model="stub")

    def judge(intent, text, received_at):  # a Judge trained on rules 1-8 only
        d, r = ("Verify", 5) if intent["action"] == "unlock" else ("Allow", 1)
        return JudgeResult(decision=d, rule=r, confidence=0.93, top_k=[(f"{d}/R{r}", 0.93)], latency_ms=0, model="stub")

    def record(request_id, text, received_at, decision, rule, intent, confidence):
        return AuditRecord(audit_id="-", request_id=request_id, received_at=received_at, device_id=LOCK,
                           intent=intent, decision=decision, rule=rule, reason=f"Rule {rule}: {rule_text(rule)}.",
                           reason_source="template", confidence=confidence, latency_ms=0, model="stub")
    return parse, judge, record


def run(children, label):
    tmp = Path(tempfile.mkdtemp())
    cp = Checkpoint(*children, audit_log=AuditLog(tmp / "a.jsonl"), queue=HumanQueue(tmp / "q.jsonl"),
                    escalate_to="human")
    print(f"\n== {label}")
    for text, at, note in CASES:
        r = cp.check(text, received_at=at)
        print(f"  [{note:22s}] {r.decision:6s} R{r.rule}  path={r.path:12s} judge said "
              f"{r.judge.decision}/R{r.judge.rule}  reason: {r.audit.reason}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", action="store_true")
    a = ap.parse_args()
    if a.stub:
        children = stub_children()
    else:
        from orchestrator.clients import local_children
        children = local_children()
    cfg = Path(tempfile.mkdtemp()) / "policy.json"
    os.environ["POLICY_CONFIG"] = str(cfg)
    cfg.write_text('{"extensions": []}'); extensions.reload()
    run(children, "policy v1: rules 1-8")
    cfg.write_text('{"extensions": ["night_unlock"]}'); extensions.reload()
    run(children, "policy v2: + rule 9 night_unlock   (same models, nothing retrained)")


if __name__ == "__main__":
    main()
