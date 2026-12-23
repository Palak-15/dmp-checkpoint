"""The checkpoint: chains Parse -> Judge -> (policy guard) -> Record, with confidence fallback.

Decision flow for one request
  1. Parse  -> intent + confidence.   No valid intent or confidence < T_parse  -> FALLBACK
  2. Judge  -> decision/rule + confidence (sees intent, registry facts and the raw text)
  3. Guard  -> the coded policy (policy/engine.py) on the same intent + registry facts
       a. guard says Block (rules 3, 6, 7 are hard facts) -> Block, whatever the Judge says
       b. Judge confidence < T_judge                       -> FALLBACK
       c. Judge and guard agree                            -> that outcome
       d. they disagree                                    -> the more restrictive outcome, flagged for review;
                                                              never Allow on a disagreement
  4. Record -> audit JSON with a reason citing the rule; appended to the hash-chained audit log

FALLBACK = the checkpoint does not act: decision Verify (rule 8), the request goes to the human queue,
or to the parent model if ESCALATE=parent and it is running locally.

The guard can be switched off (use_guard=False) to measure the Judge alone.
"""
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from pydantic import BaseModel

from common.schemas import AuditRecord, JudgeResult, ParseResult
from orchestrator.audit import AuditLog, HumanQueue
from policy.engine import decide_from_intent
from policy.extensions import enabled

RESTRICTIVENESS = {"Allow": 0, "Limit": 1, "Verify": 2, "Block": 3}
HARD_BLOCK_RULES = {3, 6, 7}  # plus every enabled extension (see policy/extensions.py)


@dataclass
class Thresholds:
    parse: float = 0.80
    judge: float = 0.70

    @classmethod
    def load(cls, path: str | Path = "config/thresholds.json") -> "Thresholds":
        p = Path(path)
        return cls(**json.loads(p.read_text())) if p.exists() else cls()


class CheckResponse(BaseModel):
    request_id: str
    decision: str
    rule: int
    escalated: bool
    escalation_reason: str | None
    path: str                        # which branch decided: agree / guard_block / disagree / fallback_* / parent
    parse: ParseResult
    judge: JudgeResult | None
    guard: tuple[str, int] | None
    audit: AuditRecord
    latency_ms: dict


@dataclass
class Checkpoint:
    parse: Callable[[str], ParseResult]
    judge: Callable[[dict | None, str, str], JudgeResult]
    record: Callable[..., AuditRecord]
    thresholds: Thresholds = field(default_factory=Thresholds.load)
    audit_log: AuditLog = field(default_factory=AuditLog)
    queue: HumanQueue = field(default_factory=HumanQueue)
    use_guard: bool = True
    escalate_to: str = field(default_factory=lambda: os.environ.get("ESCALATE", "human"))
    parent: Callable[[str, str], dict] | None = None  # parent.label.label_one, only if escalate_to == "parent"

    def check(self, text: str, request_id: str | None = None, received_at: str | None = None) -> CheckResponse:
        request_id = request_id or str(uuid.uuid4())
        # The checkpoint stamps the time itself; a time written inside the request is never trusted.
        received_at = received_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        t0 = time.perf_counter()
        lat = {}

        p = self.parse(text)
        lat["parse"] = p.latency_ms
        intent = p.intent.model_dump() if p.intent else None
        j, guard, reason = None, None, None

        if intent is None or p.confidence < self.thresholds.parse:
            decision, rule, path = "Verify", 8, "fallback_parse"
            reason = "no valid intent" if intent is None else f"parse confidence {p.confidence:.2f} < {self.thresholds.parse}"
        else:
            j = self.judge(intent, text, received_at)
            lat["judge"] = j.latency_ms
            guard = decide_from_intent(intent, text, received_at) if self.use_guard else None
            hard = HARD_BLOCK_RULES | {e.number for e in enabled()}
            if guard and guard[0] == "Block" and guard[1] in hard:
                (decision, rule), path = guard, "guard_block"
            elif j.confidence < self.thresholds.judge:
                decision, rule, path = "Verify", 8, "fallback_judge"
                top = j.top_k[0][0] if j.top_k else f"{j.decision}/R{j.rule}"
                reason = f"judge confidence {j.confidence:.2f} < {self.thresholds.judge} (top: {top})"
            elif guard is None or (j.decision, j.rule) == guard:
                decision, rule, path = j.decision, j.rule, "agree" if guard else "judge_only"
            else:
                strict = max([(j.decision, j.rule), guard], key=lambda o: RESTRICTIVENESS[o[0]])
                decision, rule, path = strict[0], strict[1], "disagree"
                reason = f"judge {j.decision}/R{j.rule} vs policy {guard[0]}/R{guard[1]}"
                if decision == "Allow":  # cannot happen (one side is stricter), kept as a hard stop
                    decision, rule = "Verify", 8

        escalated = path.startswith("fallback") or path == "disagree"
        if path.startswith("fallback") and self.escalate_to == "parent" and self.parent is not None:
            try:
                lab = self.parent(text, received_at)
                decision, rule, path = lab["decision"], lab["rule"], "parent"
                intent = lab["intent"]
                reason += " -> decided by parent"
            except Exception as e:  # parent unavailable: stay on the safe fallback
                reason += f" -> parent unavailable ({type(e).__name__})"

        conf = min(p.confidence, j.confidence if j else 1.0)
        audit = self.record(request_id=request_id, text=text, received_at=received_at, decision=decision,
                            rule=rule, intent=intent, confidence=conf)
        lat["record"] = audit.latency_ms
        lat["total"] = round((time.perf_counter() - t0) * 1000, 1)
        resp = CheckResponse(request_id=request_id, decision=decision, rule=rule, escalated=escalated,
                             escalation_reason=reason, path=path, parse=p, judge=j, guard=guard,
                             audit=audit, latency_ms=lat)
        self.audit_log.append(audit, extra={"path": path, "escalated": escalated, "escalation_reason": reason})
        if escalated and path != "parent":
            self.queue.push(resp, text)
        return resp
