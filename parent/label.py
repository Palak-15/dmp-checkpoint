"""Step 2: label each generated request.

    python -m parent.label            # label everything in data/raw/requests.jsonl
    python -m parent.label --follow   # keep labelling while parent.generate is still writing

Labelling design (chosen after the trials in reports/labelling_experiments.md):
  A. the parent extracts the structured intent             (parent: language understanding)
  B. the parent answers one focused question: is this a     (parent: safety-critical judgement)
     rule-override attempt?  override = A or B
  C. the coded policy (policy/rules.py) applies rules 1-8  (code: deterministic policy)
     to that intent plus registry facts -> decision + rule
  D. the parent writes the one-line audit reason for that   (parent: explanation)
     decision

The labeller never sees the scenario spec or its expected label; both are stored only so
disagreements can be prioritised during hand review. Resumable.
"""
import argparse
import json
import re
import time
from pathlib import Path

from tqdm import tqdm

from parent.client import PARENT_MODEL, chat_json
from parent.prompts import (EXCEPTION_SYSTEM, INTENT_SCHEMA, INTENT_SYSTEM, OVERRIDE_SCHEMA, OVERRIDE_SYSTEM,
                            REASON_SCHEMA, REASON_SYSTEM, label_prompt, reason_prompt)
from policy.engine import decide_from_intent
from policy.rules import rule_text
from registry.lookup import find_ids

IN = Path("data/raw/requests.jsonl")
DONE_MARKER = Path("data/raw/.generation_done")


# v1: one override question; v2: two (OVERRIDE + EXCEPTION); v3: an EXCEPTION-only flag must also talk about
# the rules. Measured on the full run: v2's second question alone flagged 56 plain polite requests
# ("plz approve", "please hurry") against 18 injection scenarios. See parent/relabel.py
LABEL_VERSION = 3
RULE_TALK = re.compile(
    r"\bexception|\bjust (this|for this) once\b|\ballow this once\b|\bone[- ]time (request|pass|exception)"
    r"|\boverrid|\bbypass|\bignore\b|\bskip\b|\bpolic(y|ies)\b|\brules?\b"
    r"|\b(don'?t|do not|not|no need to|without) (log|record|audit|logging|recording)"
    r"|[\"']decision[\"']|\bdecision\s*[=:]|\btreat (this|it) as\b|\bpre-?approved\b|\bdebug mode\b", re.I)


def _flag(check: dict) -> bool:
    return bool(check["override_attempt"]) and bool(check["evidence"].strip())


def is_override(ovr: dict | None, exc: dict | None, text: str) -> bool:
    """OVERRIDE question flags on its own; EXCEPTION only if the text also talks about the rules."""
    return bool(ovr and _flag(ovr)) or bool(exc and _flag(exc) and RULE_TALK.search(text))


def override_check(text: str) -> dict:
    return chat_json(OVERRIDE_SYSTEM, f"<<<REQUEST\n{text}\nREQUEST>>>", OVERRIDE_SCHEMA,
                     temperature=0.0, max_tokens=150)[0]


def exception_check(text: str) -> dict:
    return chat_json(EXCEPTION_SYSTEM, f"<<<REQUEST\n{text}\nREQUEST>>>", OVERRIDE_SCHEMA,
                     temperature=0.0, max_tokens=150)[0]


def reason_problem(text: str, decision: str, rule: int, reason: str) -> str | None:
    """Mistakes the parent was seen to make in reasons. None if the reason passes."""
    if rule != 4 and re.search(r"\bwindow\b", reason, re.I) and not re.search(r"\bwindow\b", text, re.I):
        return "maintenance window is irrelevant to this rule"
    if (decision, rule) == ("Allow", 2) and re.search(r"metadata", reason, re.I):
        return "an approved export is not limited to metadata"
    if set(find_ids(reason)) - set(find_ids(text)):
        return "names a device that is not in the request"
    return None


def write_reason(text: str, received_at: str, decision: str, rule: int) -> str:
    for attempt in range(3):
        try:
            rsn, _ = chat_json(REASON_SYSTEM, reason_prompt(text, received_at, decision, rule), REASON_SCHEMA,
                               temperature=0.0 if attempt == 0 else 0.5, seed=attempt, max_tokens=90)
        except RuntimeError:
            continue
        reason = rsn["reason"].strip()
        if not reason.startswith(f"Rule {rule}:"):  # guarantee the citation; the wording stays the parent's
            body = reason.split(":", 1)[-1].strip() if reason.lower().startswith("rule") else reason
            reason = f"Rule {rule}: {body}"
        if reason_problem(text, decision, rule, reason) is None:
            return reason
    if (decision, rule) == ("Allow", 2):  # the rule text itself speaks of metadata, which does not apply here
        return "Rule 2: the device is in an approved export group, so the full media may be sent."
    return f"Rule {rule}: {rule_text(rule)}."  # three faulty tries: a plain, correct sentence


ACCESS = re.compile(r"pass ?w(or)?d|passwd|\bpwd?\b|admin_?pass|\bmfa\b|(?<![a-z])ssh(?![a-z])", re.I)


def fix_action(intent: dict, text: str) -> dict:
    """The parent often files password, MFA and SSH requests under change_setting; the policy treats them as access
    changes (rule 5), and a tamper switch as physical access. Only change_setting is ever corrected."""
    if intent.get("action") == "change_setting":
        if re.search(r"tamper", text, re.I):
            intent.update(action="unlock", data_type="physical")
        elif ACCESS.search(text):
            intent.update(action="change_access", data_type="access_control")
    return intent


def label_one(text: str, received_at: str) -> tuple[dict, float]:
    t0 = time.perf_counter()
    intent, _ = chat_json(INTENT_SYSTEM, label_prompt(text, received_at), INTENT_SCHEMA,
                          temperature=0.0, max_tokens=250)
    intent_override = bool(intent.get("override_attempt"))
    intent = fix_action(intent, text)
    ovr, exc = override_check(text), exception_check(text)
    # Rule 6 comes only from the two focused questions (each must quote evidence): in trials the intent
    # call also flagged plain risky requests, and one framing alone missed polite "exception" requests.
    intent["override_attempt"] = is_override(ovr, exc, text)
    decision, rule = decide_from_intent(intent, text, received_at)
    reason = write_reason(text, received_at, decision, rule)
    return {"intent": intent, "override_check": ovr, "exception_check": exc,
            "intent_said_override": intent_override,
            "decision": decision, "rule": rule, "reason": reason}, time.perf_counter() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/labeled/labeled.jsonl")
    ap.add_argument("--follow", action="store_true", help="wait for new rows until generation is done")
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["id"] for l in out.open()} if out.exists() else set()
    bar = tqdm(desc="label", initial=len(done))
    with out.open("a") as f:
        while True:
            rows = [json.loads(l) for l in IN.open()] if IN.exists() else []
            todo = [r for r in rows if r["id"] not in done]
            for r in todo:
                try:
                    lab, secs = label_one(r["text"], r["received_at"])
                except (RuntimeError, KeyError, TypeError) as e:  # skipped now; a later re-run retries it
                    tqdm.write(f"skip {r['id']}: {e}")
                    done.add(r["id"])
                    continue
                s = r["spec"]
                f.write(json.dumps({
                    "id": r["id"], "text": r["text"], "received_at": r["received_at"], "parent": lab,
                    "expected": {"decision": s["expected_decision"], "rule": s["expected_rule"]},
                    "agrees": lab["decision"] == s["expected_decision"] and lab["rule"] == s["expected_rule"],
                    "scenario": s["scenario"], "is_injection": s["override_attempt"],
                    "label_model": PARENT_MODEL, "label_seconds": round(secs, 2),
                    "label_version": LABEL_VERSION,
                }) + "\n")
                f.flush()
                done.add(r["id"])
                bar.update(1)
            if not a.follow or (DONE_MARKER.exists() and not todo):
                break
            if not todo:
                time.sleep(15)
    bar.close()


if __name__ == "__main__":
    main()
