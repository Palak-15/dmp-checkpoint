"""Child 3 · Record: request + decision -> audit JSON with a plain-English reason citing the rule.

Model: google/flan-t5-small (77M params) fine-tuned on the parent's one-line reasons. The model writes
only the sentence after "Rule N:"; code adds the citation and builds the record, so the cited rule
always equals the decided rule. If the model is unsure (low confidence), or its sentence names a
different rule, the reason falls back to a fixed template.
"""
import math
import re
import time
import uuid
from pathlib import Path

import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

from common.schemas import AuditRecord
from policy.rules import rule_text
from registry.lookup import find_ids

BASE = "google/flan-t5-small"
OUT_DIR = Path("models/record")
MIN_CONF = 0.35  # below this the template reason is used (tuned in eval)


def source_text(text: str, decision: str, rule: int, intent: dict | None) -> str:
    it = intent or {}
    return (f"decision: {decision} | rule {rule}: {rule_text(rule)} | action: {it.get('action')} | "
            f"target: {it.get('target')} | version: {it.get('version')} | request: {text}")


def reason_body(reason: str) -> str:
    """Parent reason 'Rule 5: Unlocking ... needs a human.' -> 'Unlocking ... needs a human.'"""
    return re.sub(r"^\s*rule\s*r?\d+\s*[:.-]\s*", "", reason, flags=re.I).strip()


def template_reason(decision: str, rule: int, device_id: str | None) -> str:
    return f"Rule {rule}: {decision} for {device_id or 'unknown device'} because {rule_text(rule)}."


class Recorder:
    def __init__(self, path: str | Path = OUT_DIR, device: str | None = None):
        from children.data import device as pick
        self.device = pick(device)
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSeq2SeqLM.from_pretrained(path).to(self.device).eval()
        self.name = f"record:{Path(path).name}"

    @torch.no_grad()
    def write(self, body: str) -> tuple[str, float]:
        enc = self.tok(body, return_tensors="pt", truncation=True, max_length=384).to(self.device)
        out = self.model.generate(**enc, max_new_tokens=48, num_beams=1, do_sample=False, no_repeat_ngram_size=3,
                                  output_scores=True, return_dict_in_generate=True)
        gen = out.sequences[0, 1:]  # drop decoder start token
        logps = [torch.log_softmax(s[0].float(), -1)[t].item() for s, t in zip(out.scores, gen)]
        return self.tok.decode(gen, skip_special_tokens=True).strip(), math.exp(sum(logps) / max(len(logps), 1))

    def __call__(self, request_id: str, text: str, received_at: str, decision: str, rule: int,
                 intent: dict | None, confidence: float) -> AuditRecord:
        t0 = time.perf_counter()
        ids = find_ids(text)
        device_id = (intent or {}).get("target") or (ids[0] if ids else None)
        sentence, conf = self.write(source_text(text, decision, rule, intent))
        sentence = reason_body(sentence)
        wrong_rule = any(int(n) != rule for n in re.findall(r"\brule\s*(\d)", sentence, flags=re.I))
        if conf >= MIN_CONF and sentence and not wrong_rule:
            reason, src = f"Rule {rule}: {sentence}", "model"
        else:
            reason, src = template_reason(decision, rule, device_id), "template"
        return AuditRecord(audit_id=str(uuid.uuid4()), request_id=request_id, received_at=received_at,
                           device_id=device_id, intent=intent, decision=decision, rule=rule, reason=reason,
                           reason_source=src, confidence=round(min(confidence, 1.0), 4),
                           latency_ms=round((time.perf_counter() - t0) * 1000, 1), model=self.name)
